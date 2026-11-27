"""Do the generated modules fit together? Calls checked against the signatures that were actually generated (static).

Modules are generated in separate model calls. A design skeleton does not say how a class is constructed, so one call
can write `CliController(db_path)` while another wires `CliController(customer, court, booking)`: structurally both
match the design, and the application crashes on its first start (observed twice in the Sports Booking Manager).

This module reads the generated sources with `ast` (never executes them):

- `interface_summary` describes what was really generated (constructors, public functions and methods) for the model
  that writes the entry point, so it wires the real classes instead of guessing from UML attributes;
- `check_calls` finds calls to project classes and functions whose arguments cannot bind to the generated signature
  (too many positional arguments, a missing required argument, an unknown keyword).

Only what can be decided statically is reported: calls through attributes of objects, `*args`/`**kwargs` on either
side, decorated classes (dataclasses generate their own constructor) and classes whose base is not a project class are
skipped, never guessed.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field


@dataclass
class Signature:
    name: str
    path: str
    positional: list[tuple[str, bool]] = field(default_factory=list)   # (name, has default), after self/cls
    keyword_only: list[tuple[str, bool]] = field(default_factory=list)
    positional_only: int = 0          # how many of `positional` cannot be passed by keyword
    varargs: bool = False
    varkw: bool = False
    text: str = ""                    # how it reads in the source, e.g. "(self, db_path: str = 'x')"
    is_class: bool = False

    def describe(self) -> str:
        return f"{self.name}{self.text}"


@dataclass
class WiringIssue:
    path: str          # the file with the call
    line: int
    callee: str        # Class or function name
    defined_in: str
    detail: str


def module_name(path: str) -> str:
    """reserve/controllers.py -> reserve.controllers; reserve/__init__.py -> reserve."""
    parts = path[:-3].split("/") if path.endswith(".py") else path.split("/")
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _signature(name: str, path: str, fn: ast.FunctionDef | ast.AsyncFunctionDef, skip_first: bool, is_class: bool) -> Signature:
    args = fn.args
    pos = [*args.posonlyargs, *args.args]
    n_posonly = len(args.posonlyargs)
    if skip_first and pos:
        pos = pos[1:]
        n_posonly = max(0, n_posonly - 1)
    defaults_from = len(pos) - len(args.defaults)
    positional = [(a.arg, i >= defaults_from) for i, a in enumerate(pos)]
    keyword_only = [(a.arg, d is not None) for a, d in zip(args.kwonlyargs, args.kw_defaults)]
    try:
        text = "(" + ast.unparse(args) + ")"
    except Exception:  # pragma: no cover - unparse of valid args does not fail
        text = "(...)"
    return Signature(name, path, positional, keyword_only, n_posonly, args.vararg is not None, args.kwarg is not None,
                     text, is_class)


def _class_signature(node: ast.ClassDef, path: str) -> Signature | None:
    """The constructor of a class, or None when it cannot be known statically."""
    if node.decorator_list:                     # @dataclass and friends generate __init__
        return None
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == "__init__":
            return _signature(node.name, path, item, skip_first=True, is_class=True)
    if not node.bases or all(isinstance(b, ast.Name) and b.id == "object" for b in node.bases):
        return Signature(node.name, path, text="()", is_class=True)
    return None                                 # inherited constructor (resolved by the caller when the base is known)


def collect_signatures(sources: dict[str, str]) -> dict[str, dict[str, Signature]]:
    """module name -> {top-level class or function name -> signature} for every parsable .py file."""
    result: dict[str, dict[str, Signature]] = {}
    bases: dict[tuple[str, str], list[str]] = {}
    for path, text in sources.items():
        if not path.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        mod = module_name(path)
        table = result.setdefault(mod, {})
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                sig = _class_signature(node, path)
                if sig is not None:
                    table[node.name] = sig
                elif not node.decorator_list and all(isinstance(b, ast.Name) for b in node.bases):
                    bases[(mod, node.name)] = [b.id for b in node.bases if isinstance(b, ast.Name)]
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.decorator_list:
                table[node.name] = _signature(node.name, path, node, skip_first=False, is_class=False)
    # A class without its own __init__ inherits the constructor of a single project base class (one level is enough
    # for generated code; anything else stays unknown).
    for (mod, name), names in bases.items():
        if len(names) == 1:
            base = result.get(mod, {}).get(names[0]) or next(
                (t[names[0]] for t in result.values() if names[0] in t and t[names[0]].is_class), None)
            if base is not None and base.is_class:
                result[mod][name] = Signature(name, base.path, base.positional, base.keyword_only, base.positional_only,
                                              base.varargs, base.varkw, base.text, True)
    return result


def _resolve(module: str, level: int, current: str, is_package: bool) -> str:
    if level == 0:
        return module
    parts = current.split(".")
    base = parts if is_package else parts[:-1]
    base = base[: len(base) - (level - 1)] if level > 1 else base
    return ".".join([*base, module] if module else base)


def _bindings(tree: ast.Module, current: str, is_package: bool, signatures: dict[str, dict[str, Signature]]):
    """Names in this module that refer to project classes/functions, and aliases of project modules."""
    names: dict[str, Signature] = dict(signatures.get(current, {}))
    modules: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            source = _resolve(node.module or "", node.level, current, is_package)
            for alias in node.names:
                local = alias.asname or alias.name
                if source in signatures and alias.name in signatures[source]:
                    names[local] = signatures[source][alias.name]
                elif f"{source}.{alias.name}" in signatures:
                    modules[local] = f"{source}.{alias.name}"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in signatures:
                    modules[alias.asname or alias.name] = alias.name
    return names, modules


def _check(call: ast.Call, sig: Signature) -> str:
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        return ""                                       # *args / **kwargs at the call: not decidable
    given = len(call.args)
    keywords = [k.arg for k in call.keywords if k.arg]
    params = sig.positional
    if given > len(params) and not sig.varargs:
        return (f"passes {given} positional argument{'s' if given != 1 else ''}, but the generated "
                f"{'constructor' if sig.is_class else 'function'} takes at most {len(params)}")
    named = {n for n, _ in params[sig.positional_only:]} | {n for n, _ in sig.keyword_only}
    unknown = [k for k in keywords if k not in named]
    if unknown and not sig.varkw:
        return f"passes the unknown keyword argument{'s' if len(unknown) > 1 else ''} {', '.join(unknown)}"
    filled = {n for n, _ in params[:given]} | set(keywords)
    missing = [n for n, has_default in params if not has_default and n not in filled]
    missing += [n for n, has_default in sig.keyword_only if not has_default and n not in filled]
    if missing:
        return f"does not pass the required argument{'s' if len(missing) > 1 else ''} {', '.join(missing)}"
    return ""


def check_calls(sources: dict[str, str]) -> list[WiringIssue]:
    """Calls between project modules that cannot bind to the generated signatures."""
    signatures = collect_signatures(sources)
    issues: list[WiringIssue] = []
    for path, text in sorted(sources.items()):
        if not path.endswith(".py") or path.startswith("tests/"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        issues.extend(_calls_in(path, tree, signatures))
    return issues


def _calls_in(path: str, tree: ast.Module, signatures: dict[str, dict[str, Signature]]) -> list[WiringIssue]:
    issues: list[WiringIssue] = []
    names, modules = _bindings(tree, module_name(path), path.endswith("__init__.py"), signatures)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        sig = None
        if isinstance(node.func, ast.Name):
            sig = names.get(node.func.id)
        elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
            target = modules.get(node.func.value.id)
            if target:
                sig = signatures.get(target, {}).get(node.func.attr)
        if sig is None:
            continue
        problem = _check(node, sig)
        if problem:
            call = ast.unparse(node)
            issues.append(WiringIssue(path, node.lineno, sig.name, sig.path,
                                      f"{path}:{node.lineno} calls `{call[:160]}`: it {problem}. "
                                      f"{sig.path} defines `{sig.describe()}`."))
    return issues


def _top_names(tree: ast.Module) -> set[str]:
    """Names a module defines at its top level (classes, functions, assignments, imports)."""
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                names |= {n.id for n in ast.walk(target) if isinstance(n, ast.Name)}
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names |= {(a.asname or a.name).split(".")[0] for a in node.names}
        elif isinstance(node, (ast.If, ast.Try)):
            names |= _top_names(ast.Module(body=node.body, type_ignores=[]))
    return names


def check_test_calls(sources: dict[str, str]) -> list[WiringIssue]:
    """Generated tests against the generated application (static, before anything runs): imports of project names
    that do not exist, and calls of project classes/functions whose arguments cannot bind to the real signature.
    A test that fails on either would report a "failure" of the application that is really the test's guess."""
    app = {p: t for p, t in sources.items() if p.endswith(".py") and not p.startswith("tests/")}
    signatures = collect_signatures(app)
    defined: dict[str, set[str]] = {}
    for path, text in app.items():
        try:
            defined[module_name(path)] = _top_names(ast.parse(text))
        except SyntaxError:
            continue
    issues: list[WiringIssue] = []
    for path, text in sorted(sources.items()):
        if not (path.startswith("tests/") and path.endswith(".py")):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError as e:
            issues.append(WiringIssue(path, e.lineno or 0, "", path, f"{path} does not parse: line {e.lineno}: {e.msg}."))
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module in defined:
                for alias in node.names:
                    if alias.name != "*" and alias.name not in defined[node.module] \
                            and f"{node.module}.{alias.name}" not in defined:
                        issues.append(WiringIssue(path, node.lineno, alias.name, node.module,
                                                  f"{path}:{node.lineno} imports `{alias.name}` from {node.module}, "
                                                  f"which does not define it."))
        issues.extend(_calls_in(path, tree, signatures))
    return issues


def interface_summary(sources: dict[str, str], limit: int = 12000) -> str:
    """What was actually generated, per module: constructors and public functions/methods with their parameters."""
    lines: list[str] = []
    for path, text in sorted(sources.items()):
        if not path.endswith(".py") or path.startswith("tests/"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError as e:
            lines.append(f"{path}: (does not parse: line {e.lineno})")
            continue
        entries: list[str] = []
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                sig = _class_signature(node, path)
                head = f"  class {node.name}" + (f"({', '.join(ast.unparse(b) for b in node.bases)})" if node.bases else "")
                ctor = (f"constructor {node.name}{sig.text}" if sig is not None else
                        "constructor generated by a decorator or inherited")
                entries.append(f"{head}: {ctor}")
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and not item.name.startswith("_"):
                        entries.append(f"    def {item.name}({ast.unparse(item.args)})"
                                       + (f" -> {ast.unparse(item.returns)}" if item.returns else ""))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                entries.append(f"  def {node.name}({ast.unparse(node.args)})"
                               + (f" -> {ast.unparse(node.returns)}" if node.returns else ""))
        if entries:
            lines.append(f"{path} (import as {module_name(path)}):")
            lines.extend(entries)
    text = "\n".join(lines)
    return text if len(text) <= limit else text[:limit] + "\n(truncated)"
