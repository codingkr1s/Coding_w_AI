"""Small, checkable repairs: targeted edits instead of whole-file rewrites, and the complete source a repair needs.

Observed failure (Battleships, 63 tests): the Tester saw source files cut off at a few thousand characters and was asked
to return the COMPLETE new content of every file it changed. The rewritten module lost code it had never seen; isolated
validation measured 38 regressions. Three deterministic pieces prevent that class of failure:

- `apply_edits` applies `find -> replace` edits. An excerpt that does not occur exactly once is refused (no fuzzy
  matching, no guessing), so an edit cannot touch code outside the excerpt the model quoted.
- `completeness_problems` refuses a whole-file replacement that looks truncated: it loses top-level definitions or
  shrinks a substantial file far below its size, before anything runs.
- `repair_context` gives the model the complete definitions on the failing path (each failing test function, the
  application functions/classes named in tracebacks and failure locations), never a definition cut in half.
"""

from __future__ import annotations

import ast
import hashlib
import re
from typing import Iterable

_FRAME = re.compile(r"(?P<file>[\w./\\-]+\.py):(?P<line>\d+)")
_NUMBERED = re.compile(r"^ *\d+\| ?", re.M)
CONTEXT_LIMIT = 60_000          # characters of source in one diagnosis; whole definitions only


def _norm(text: str) -> str:
    return text.replace("\r\n", "\n")


def apply_edits(current: dict[str, str], edits: Iterable) -> tuple[dict[str, str], list[str]]:
    """{path: new content} for the edited files, and the problems (an edit that cannot be applied exactly)."""
    out: dict[str, str] = {}
    problems: list[str] = []
    for edit in edits:
        path, find, replace = edit.path, _norm(edit.find), _norm(edit.replace)
        text = out.get(path, current.get(path))
        if text is None:
            problems.append(f"{path}: no such file (an edit can only change an existing file).")
            continue
        text = _norm(text)
        if not find.strip():
            problems.append(f"{path}: an edit quoted no text to replace.")
            continue
        count = text.count(find)
        if count == 0 and _NUMBERED.search(find):            # the excerpt was copied with the context's line numbers
            find, replace = _NUMBERED.sub("", find), _NUMBERED.sub("", replace)
            count = text.count(find)
        if count != 1:
            stripped = find.strip("\n")
            if stripped and text.count(stripped) == 1:          # the model only added/dropped surrounding newlines
                find, replace, count = stripped, replace.strip("\n"), 1
        if count == 0:
            problems.append(f"{path}: the quoted text does not occur in the file (it must be copied exactly, with its "
                            f"indentation): {find.strip().splitlines()[0][:100] if find.strip() else ''!r}")
            continue
        if count > 1:
            problems.append(f"{path}: the quoted text occurs {count} times; quote more surrounding lines so it is unique.")
            continue
        out[path] = text.replace(find, replace, 1)
    return out, problems


def _top_level(text: str) -> set[str] | None:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
            if isinstance(node, ast.ClassDef):
                names |= {f"{node.name}.{n.name}" for n in node.body
                          if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    return names


def completeness_problems(path: str, old: str | None, new: str) -> list[str]:
    """Signs that a replacement of an existing file is incomplete (truncated output, a rewrite from a partial view)."""
    if old is None or not path.endswith(".py"):
        return []
    before, after = _top_level(old), _top_level(new)
    if before is None or after is None:
        return []                         # a syntax error is reported by the static checks
    lost = sorted(before - after)
    problems = []
    if lost:
        problems.append(f"{path}: the new version drops {len(lost)} definition(s) the file has now "
                        f"({', '.join(lost[:6])}{', …' if len(lost) > 6 else ''}). A repair of one failure must not "
                        "remove unrelated code.")
    if len(old) > 800 and len(new) < 0.6 * len(old):
        problems.append(f"{path}: the new version is {len(new)} characters long instead of {len(old)}; it looks "
                        "truncated.")
    return problems


def candidate_hash(files: dict[str, str]) -> str:
    """The identity of a candidate (to never validate the same candidate twice)."""
    h = hashlib.sha256()
    for path in sorted(files):
        h.update(path.encode() + b"\0" + _norm(files[path]).encode() + b"\0")
    return h.hexdigest()[:16]


def _definitions(text: str) -> list[tuple[str, int, int]]:
    """(qualified name, first line, last line) of every function, method and class (decorators included)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    out: list[tuple[str, int, int]] = []

    def visit(nodes, prefix=""):
        for n in nodes:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                start = min([d.lineno for d in n.decorator_list] + [n.lineno])
                out.append((prefix + n.name, start, n.end_lineno or n.lineno))
                if isinstance(n, ast.ClassDef):
                    visit(n.body, prefix + n.name + ".")
    visit(tree.body)
    return out


def _enclosing(text: str, line: int) -> tuple[str, int, int] | None:
    """The innermost function (or else class) that contains a line."""
    best = None
    for name, start, end in _definitions(text):
        if start <= line <= end and (best is None or end - start < best[2] - best[1]):
            best = (name, start, end)
    return best


def _named(text: str, symbol: str) -> tuple[str, int, int] | None:
    for name, start, end in _definitions(text):
        if name == symbol or name.endswith("." + symbol):
            return name, start, end
    return None


def _header(text: str) -> str:
    """Imports and module-level constants of a test file (what the test function relies on)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return ""
    lines = text.splitlines()
    keep = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign))]
    return "\n".join("\n".join(lines[n.lineno - 1:n.end_lineno]) for n in keep)


def _is_test(path: str) -> bool:
    return path.startswith("tests/") or "/test_" in path or path.rsplit("/", 1)[-1].startswith("test_")


def _called(text: str, start: int, end: int) -> set[str]:
    """Names a definition calls (functions, methods, classes): `f(...)`, `obj.method(...)`, `Class(...)`."""
    import textwrap
    snippet = textwrap.dedent("\n".join(text.splitlines()[start - 1:end]))
    try:
        tree = ast.parse(snippet)
    except SyntaxError:
        return set()
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                out.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                out.add(node.func.attr)
    return out - {"__init__"}


def _classes(text: str, path: str) -> set[tuple[str, str]]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    return {(path, n.name) for n in tree.body if isinstance(n, ast.ClassDef)}


def _match(path: str, sources: dict[str, str]) -> str | None:
    path = path.replace("\\", "/")
    if path in sources:
        return path
    hits = [p for p in sources if path.endswith("/" + p) or p.endswith("/" + path)]
    return max(hits, key=len) if hits else None


def repair_context(sources: dict[str, str], cases: list, locations: list[dict] | None = None,
                   limit: int = CONTEXT_LIMIT) -> str:
    """The complete source the repair of these failing tests needs, with line numbers, whole definitions only."""
    wanted: dict[str, dict[str, tuple[int, int]]] = {}   # path -> {qualified name: (start, end)}
    headers: dict[str, str] = {}

    def want(path: str | None, found) -> None:
        if path and found:
            wanted.setdefault(path, {})[found[0]] = (found[1], found[2])

    for case in cases:
        test_path = _match(getattr(case, "file", "") or case.id.split("::")[0], sources)
        if test_path:
            headers.setdefault(test_path, _header(sources[test_path]))
            name = case.id.split("::")[-1].split("[")[0]
            want(test_path, _named(sources[test_path], name))
        for m in _FRAME.finditer(getattr(case, "traceback", "") or ""):
            path = _match(m.group("file"), sources)
            if path:
                want(path, _enclosing(sources[path], int(m.group("line"))))
    for loc in locations or []:
        path = _match(loc.get("path", ""), sources)
        if path and loc.get("symbol"):
            want(path, _named(sources[path], loc["symbol"]))
    # The code under test: an assertion that fails without an exception has no application frame in its traceback, so
    # the application functions the test calls (and what they call, one level further) are added by name.
    test_paths = [p for p in wanted if _is_test(p)]
    reached: set[tuple[str, str]] = set()
    names = set().union(*(_called(sources[p], *span) for p in test_paths for span in wanted[p].values())) if test_paths else set()
    for _hop in range(2):
        found_now: list[tuple[str, str, int, int]] = []
        for path, text in sources.items():
            if _is_test(path) or not path.endswith(".py"):
                continue
            classes = _classes(text, path)
            for qual, start, end in _definitions(text):
                last = qual.rsplit(".", 1)[-1]
                if last not in names or (path, qual) in reached:
                    continue
                if (path, qual) in classes:            # a constructed class: its constructor, not the whole class
                    ctor = _named(text, qual + ".__init__")
                    if ctor and (path, ctor[0]) not in reached:
                        found_now.append((path, ctor[0], ctor[1], ctor[2]))
                else:
                    found_now.append((path, qual, start, end))
        names = set()
        for path, qual, start, end in found_now[:16]:
            reached.add((path, qual))
            wanted.setdefault(path, {})[qual] = (start, end)
            names |= _called(sources[path], start, end)
    for path in wanted:
        headers.setdefault(path, _header(sources[path]))
    # A method on the failing path brings its class's constructor (how the object is built matters for most fixes).
    for path, defs in list(wanted.items()):
        for name in list(defs):
            if "." in name:
                ctor = _named(sources[path], name.rsplit(".", 1)[0] + ".__init__")
                if ctor:
                    defs.setdefault(ctor[0], (ctor[1], ctor[2]))

    parts: list[str] = []
    used, left_out = 0, []
    order = sorted(wanted, key=lambda p: (p.startswith("tests/") or "/test_" in p, p))   # application code first
    for path in order:
        lines = sources[path].splitlines()
        blocks = []
        if headers.get(path):
            blocks.append(f"# module header\n{headers[path]}")
        spans = sorted(set(wanted[path].values()))
        merged: list[list[int]] = []
        for start, end in spans:              # nested definitions (a method inside its class) are shown once
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        for start, end in merged:
            body = "\n".join(f"{n:>4}| {lines[n - 1]}" for n in range(start, end + 1))
            if used + len(body) > limit:
                left_out.append(f"{path}:{start}-{end}")
                continue
            used += len(body)
            blocks.append(body)
        if blocks:
            parts.append(f"#### {path}\n" + "\n...\n".join(blocks))
    if left_out:
        parts.append("(Not shown, to stay within the limit; read them with read_file and a symbol: "
                     + ", ".join(left_out[:12]) + ")")
    return "\n\n".join(parts)
