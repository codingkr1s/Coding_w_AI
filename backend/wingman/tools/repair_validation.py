"""Validate a proposed repair before it can replace working code (deterministic, no AI).

The proposal is applied to a COPY of the application in a temporary directory; the project is never written. On that
copy Wingman runs:

  1. static checks  syntax (compile), public symbols the change removes that other files use, tests removed or
                    weakened (fewer assertions, fewer requirement markers), files outside the diagnosis' scope;
  2. the test suite in the existing sandbox (Docker; the unsandboxed runner only when explicitly allowed), which also
                    covers pytest collection, imports and application start-up as the tests exercise them;
  3. a comparison with the baseline: the latest test run, only if it is valid for the current code (by content). Tests
                    are matched by id, so a "better" count from deleted, skipped or uncollectable tests is not an
                    improvement.

Outcomes (RepairValidation.outcome):
    improvement        at least one failing test passes, no test regressed, nothing removed or skipped, collection ok
    no_improvement     the candidate runs as well as before, but no failing test passes
    regression         a previously passing test fails, is skipped or missing, or a blocking static finding
    collection_failed  the candidate makes a test module uncollectable (syntax/import), or does not compile
    blocked            the candidate could not be run (no sandbox, the run did not finish)
    not_comparable     there is no baseline for the current code: the candidate's own result is shown, nothing more

Only `improvement` may be applied through the normal path. Anything else needs a separate, recorded override.
"""

from __future__ import annotations

import ast
import hashlib
import re
import shutil
import tempfile
import time
from pathlib import Path

from ..models.code import RepairValidation, TestCaseResult, TestDelta, TestReport, ValidationIssue, is_collection_error
from . import sandbox

_IGNORE = shutil.ignore_patterns("__pycache__", ".pytest_cache", ".git", ".env", ".wingman-junit.xml")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def is_test_path(path: str) -> bool:
    return path.startswith("tests/") or Path(path).name.startswith("test_") or path.endswith("conftest.py")


def scope_of(paths: list[str]) -> str:
    tests = [p for p in paths if is_test_path(p)]
    return "" if not paths else "tests" if len(tests) == len(paths) else "code" if not tests else "mixed"


FIXABLE = {"code_defect": "code", "test_defect": "tests"}
_RANK = {"high": 3, "medium": 2, "low": 1}


def diagnosis_scope(classification: str, causes: list, paths: list[str]) -> tuple[str, str]:
    """Which kind of files a diagnosis may change ("code" | "tests" | "") and, when that is not everything the model
    proposed, why (shown to the developer).

    A proposal changes source files OR test files, never both: a code repair and a test correction are judged by
    different evidence. With `multiple_causes` the scope comes from the causes the Tester named as code or test defects
    AND the files it actually proposed; when it proposed both kinds, the more confident cause wins (code on a tie,
    because the requirement is the reference and the test must not be bent to the code). The other kind is set aside
    and can be diagnosed on its own failure group."""
    if classification in FIXABLE:
        return FIXABLE[classification], ""
    label = classification.replace("_", " ")
    if classification != "multiple_causes":
        return "", (f"A diagnosis of '{label}' does not change files: the code and the tests are not where the problem "
                    "is (or the evidence does not decide)." + (" The files the model returned anyway were set aside."
                                                               if paths else ""))
    allowed: dict[str, int] = {}
    for c in causes:
        kind = FIXABLE.get(getattr(c, "classification", ""))
        if kind:
            allowed[kind] = max(allowed.get(kind, 0), _RANK.get(getattr(c, "confidence", ""), 0))
    if not allowed:
        return "", ("The Tester found several causes, but none of them is a code or test defect it could fix "
                    "(ambiguous requirement, design or environment).")
    if not paths:
        return "", ("The Tester found several independent causes but was not sure enough to change files for any of "
                    "them together. Diagnose one failure group at a time.")
    proposed = {"tests" if is_test_path(p) else "code" for p in paths}
    candidates = [k for k in allowed if k in proposed]
    if not candidates:
        return "", ("The proposed files do not belong to any cause the Tester classified as a code or test defect, so "
                    "they were set aside.")
    if len(candidates) == 1:
        other = proposed - {candidates[0]}
        return candidates[0], ("" if not other else
                               f"Only the {candidates[0]} change belongs to a diagnosed defect; the rest was set aside.")
    best = max(candidates, key=lambda k: (allowed[k], k == "code"))
    other = "test" if best == "code" else "code"
    return best, (f"Code and test changes are never combined in one proposal. This one contains only the "
                  f"{'code repair' if best == 'code' else 'test correction'}; the {other} changes were set aside. "
                  "Diagnose the remaining failure groups separately.")


def cause_tests(causes: list, kind: str, failing: list) -> set[str]:
    """The failing test ids the causes of one kind ("code" | "tests") explain (causes name tests by id or name)."""
    names = {t for c in causes if FIXABLE.get(getattr(c, "classification", "")) == kind for t in getattr(c, "tests", [])}
    return {c.id for c in failing
            if any(t == c.id or c.id.endswith("::" + t) or (c.name and t == c.name) for t in names)}


def public_symbols(text: str) -> set[str] | None:
    """Top-level public classes/functions and the public methods of public classes ("Class.method")."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    out: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            out.add(node.name)
            if isinstance(node, ast.ClassDef):
                out |= {f"{node.name}.{m.name}" for m in node.body
                        if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and not m.name.startswith("_")}
        elif isinstance(node, ast.Assign):
            out |= {t.id for t in node.targets if isinstance(t, ast.Name) and not t.id.startswith("_") and t.id.isupper()}
    return out


def _tests(text: str) -> dict[str, tuple[int, int, int]] | None:
    """test function name -> (assert statements, requirement markers, skip/xfail marks or calls)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    out: dict[str, tuple[int, int, int]] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            asserts = sum(isinstance(n, ast.Assert) or (isinstance(n, ast.Call) and getattr(n.func, "attr", "") in
                                                       ("raises", "assert_called_once_with", "assert_called_with"))
                          for n in ast.walk(node))
            markers = sum("requirement" in ast.unparse(d) or "criterion" in ast.unparse(d) for d in node.decorator_list)
            skips = sum(any(k in ast.unparse(d) for k in ("skip", "xfail")) for d in node.decorator_list) + sum(
                isinstance(n, ast.Call) and getattr(n.func, "attr", "") in ("skip", "xfail", "importorskip")
                for n in ast.walk(node))
            out[node.name] = (asserts, markers, skips)
    return out


def _used_elsewhere(symbol: str, path: str, sources: dict[str, str]) -> list[str]:
    name = symbol.split(".")[-1]
    word = re.compile(rf"\b{re.escape(name)}\b")
    return sorted(p for p, t in sources.items() if p != path and p.endswith(".py") and word.search(t))


def static_issues(before: dict[str, str], after: dict[str, str], sources: dict[str, str], scope: str = "") -> list[ValidationIssue]:
    """Findings that need no test run. `before`: current content of the changed files; `sources`: all files now."""
    issues: list[ValidationIssue] = []
    for path, new in after.items():
        if not path.endswith(".py"):
            continue
        try:
            compile(new, path, "exec")
        except SyntaxError as e:
            issues.append(ValidationIssue(kind="syntax", path=path, detail=f"Syntax error in {path} line {e.lineno}: {e.msg}"))
            continue
        old = before.get(path)
        if old is None:
            continue
        from .patching import completeness_problems
        for problem in completeness_problems(path, old, new):
            issues.append(ValidationIssue(kind="incomplete", path=path, detail=problem))
        if not is_test_path(path):
            old_syms, new_syms = public_symbols(old), public_symbols(new)
            if old_syms is not None and new_syms is not None:
                for symbol in sorted(old_syms - new_syms):
                    users = _used_elsewhere(symbol, path, sources)
                    issues.append(ValidationIssue(
                        kind="removed_symbol", path=path, symbol=symbol, blocking=bool(users),
                        detail=f"The change removes {symbol} from {path}"
                               + (f"; it is still used in {', '.join(users[:4])}." if users else " (not used elsewhere).")))
        else:
            old_tests, new_tests = _tests(old), _tests(new)
            if old_tests is None or new_tests is None:
                continue
            for name in sorted(set(old_tests) - set(new_tests)):
                issues.append(ValidationIssue(kind="removed_test", path=path, symbol=name,
                                              detail=f"The change removes the test {name} from {path}."))
            for name in sorted(set(old_tests) & set(new_tests)):
                (a0, m0, s0), (a1, m1, s1) = old_tests[name], new_tests[name]
                if s1 > s0:
                    issues.append(ValidationIssue(kind="weakened_test", path=path, symbol=name,
                                                  detail=f"{name} is now skipped or expected to fail: it would stop checking."))
                elif m1 < m0:
                    issues.append(ValidationIssue(kind="weakened_test", path=path, symbol=name,
                                                  detail=f"{name} loses its requirement marker: coverage would drop."))
                elif a1 < a0:
                    issues.append(ValidationIssue(kind="weakened_test", path=path, symbol=name, blocking=False,
                                                  detail=f"{name} has fewer checks ({a0} -> {a1}). Justified only if the "
                                                         "requirement does not ask for what was removed."))
    if scope == "code":
        for path in after:
            if is_test_path(path):
                issues.append(ValidationIssue(kind="scope", path=path, detail=f"A code repair must not edit the test {path}."))
    elif scope == "tests":
        for path in after:
            if not is_test_path(path):
                issues.append(ValidationIssue(kind="scope", path=path, detail=f"A test correction must not edit {path}."))
    return issues


def _ran(cases: list[TestCaseResult]) -> dict[str, str]:
    return {c.id: c.outcome for c in cases if not is_collection_error(c)}


def compare(baseline: list[TestCaseResult], candidate: list[TestCaseResult]) -> TestDelta:
    old, new = _ran(baseline), _ran(candidate)
    bad = ("failed", "error")
    return TestDelta(
        fixed=sorted(t for t, o in old.items() if o in bad and new.get(t) == "passed"),
        regressed=sorted(t for t, o in old.items() if o == "passed" and new.get(t) in bad),
        still_failing=sorted(t for t, o in old.items() if o in bad and new.get(t) in bad),
        newly_skipped=sorted(t for t, o in old.items() if o in ("passed", "failed", "error") and new.get(t) == "skipped"),
        missing=sorted(t for t in old if t not in new),
        added=sorted(t for t in new if t not in old),
    )


def _counts(cases: list[TestCaseResult]) -> dict[str, int]:
    ran = [c for c in cases if not is_collection_error(c)]
    out = {k: sum(c.outcome == k for c in ran) for k in ("passed", "failed", "error", "skipped")}
    out["collection_errors"] = len(cases) - len(ran)
    return out


def judge(baseline: TestReport | None, cases: list[TestCaseResult], run_error: str, issues: list[ValidationIssue],
          targeted: set[str]) -> tuple[str, str, TestDelta]:
    blocking = [i for i in issues if i.blocking]
    delta = compare(baseline.cases if baseline else [], cases)
    new_collection = [c.name or c.id for c in cases if is_collection_error(c)]
    old_collection = {c.name or c.id for c in (baseline.cases if baseline else []) if is_collection_error(c)}
    if any(i.kind == "syntax" for i in blocking):
        return "collection_failed", "The candidate does not compile: " + "; ".join(
            i.detail for i in blocking if i.kind == "syntax"), delta
    if [m for m in new_collection if m not in old_collection]:
        return "collection_failed", ("With the candidate, pytest cannot import " + ", ".join(
            m for m in new_collection if m not in old_collection) + ": tests of that module would not run at all."), delta
    if run_error and not cases:
        return "blocked", f"The candidate's test run did not finish: {run_error}", delta
    if baseline is None:
        return "not_comparable", ("There is no test run for the current code to compare with. The candidate's own run: "
                                  + ", ".join(f"{v} {k}" for k, v in _counts(cases).items() if v)), delta
    if delta.regressed or delta.newly_skipped or delta.missing:
        parts = []
        if delta.regressed:
            parts.append(f"{len(delta.regressed)} previously passing test(s) fail")
        if delta.newly_skipped:
            parts.append(f"{len(delta.newly_skipped)} test(s) that ran before are now skipped")
        if delta.missing:
            parts.append(f"{len(delta.missing)} test(s) of the baseline are missing")
        return "regression", "Regression: " + "; ".join(parts) + ".", delta
    if blocking:
        return "regression", "Blocked by the static checks: " + "; ".join(i.detail for i in blocking[:3]), delta
    if delta.fixed and targeted and not set(delta.fixed) & targeted:
        return "no_improvement", (f"{len(delta.fixed)} other test(s) pass with the candidate, but none of the "
                                  f"{len(targeted)} it was meant to fix; no regression."), delta
    if delta.fixed:
        aimed = len([t for t in delta.fixed if t in targeted]) if targeted else len(delta.fixed)
        return "improvement", (f"{len(delta.fixed)} failing test(s) pass with the candidate"
                               + (f" ({aimed} of the {len(targeted)} it was meant to fix)" if targeted else "")
                               + f"; no regression; {len(delta.still_failing)} still failing."), delta
    return "no_improvement", "No failing test passes with the candidate (and none regressed).", delta


async def validate(settings, app_root: Path, files: dict[str, str], before: dict[str, str], sources: dict[str, str],
                   baseline: TestReport | None, baseline_version: int, code_version: int, fingerprint: dict[str, str],
                   targeted: set[str], scope: str = "", image: str | None = None, status=None) -> RepairValidation:
    """Run the candidate on a temporary copy. The project directory is only read (copied)."""
    started = time.time()
    issues = static_issues(before, files, {**sources, **files}, scope)
    record = RepairValidation(outcome="blocked", summary="", ran_at=started, base_code_version=code_version,
                              base_fingerprint=fingerprint, candidate_hashes={p: sha(t) for p, t in files.items()},
                              baseline_run_version=baseline_version if baseline else 0, issues=issues,
                              baseline_counts=_counts(baseline.cases) if baseline else {},
                              baseline_collected=len(_ran(baseline.cases)) if baseline else 0)
    if any(i.kind == "syntax" for i in issues):
        record.outcome, record.summary, record.delta = judge(baseline, [], "", issues, targeted)
        return record
    status = status or await sandbox.select_runner(settings)
    record.runner = status.runner
    if not status.available:
        record.summary = f"Not validated: no sandbox is available ({status.detail}). The candidate is unverified."
        return record
    with tempfile.TemporaryDirectory(prefix="wingman-candidate-") as tmp:
        work = Path(tmp) / "app"
        shutil.copytree(app_root, work, ignore=_IGNORE)
        root = work.resolve()
        for path, text in files.items():
            target = (work / path).resolve()
            if root not in target.parents:
                record.issues.append(ValidationIssue(kind="unsafe_path", path=path, detail=f"{path} is outside the application."))
                record.summary = "Not validated: the candidate writes outside the application."
                return record
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        candidate_sources = {p.relative_to(work).as_posix(): p.read_text(encoding="utf-8", errors="replace")
                             for p in work.rglob("*.py")}
        try:
            raw = await sandbox.run_tests(status, settings, work, image=image)
        except Exception as e:   # a sandbox failure is never a pass
            record.summary = f"Not validated: the sandbox run failed to start ({e})."
            return record
    record.duration = round(time.time() - started, 2)
    record.output_tail = raw.output[-2000:]
    run_error = sandbox.explain_exit(raw.exit_code, raw.timed_out)
    try:
        cases = sandbox.parse_junit(raw.junit, candidate_sources)
    except Exception as e:
        cases, run_error = [], run_error or f"unreadable test report: {e}"
    if not cases and not run_error:
        run_error = "no test results (the run produced no report)"
    record.candidate_counts = _counts(cases)
    record.candidate_collected = len(_ran(cases))
    record.collection_errors = [c.name or c.id for c in cases if is_collection_error(c)]
    record.outcome, record.summary, record.delta = judge(baseline, cases, run_error, record.issues, targeted)
    record.targeted_total = len(targeted)
    record.targeted_fixed = len([t for t in record.delta.fixed if t in targeted])
    return record
