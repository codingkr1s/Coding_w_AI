"""Test quality, deterministically: which acceptance criteria are actually checked, whether the real entry point is
exercised (CLI as a process, API through an HTTP client), and which mutation survivors point at untested behaviour.

Nothing here calls an LLM or executes code. Evidence comes from the test sources (AST), the last test run and the
last mutation run. Mapping a test to an acceptance criterion uses the `criterion` marker; for suites without markers a
wording-based mapping is offered and labelled "inferred" (a hint, not evidence).
"""

from __future__ import annotations

import ast
import re
from typing import Any

from ..models.code import CodeManifest, TestReport
from ..models.design import DesignModel
from ..models.requirements import RequirementsDoc
from ..models.verification import (
    CriterionCoverage, EntryPointEvidence, MutationReport, QualityGap, TestQualityReport,
)
from .codegen import package_name
from .pyast import criterion_markers, requirement_markers, test_facts

_STOP = {"the", "and", "a", "an", "to", "of", "is", "it", "when", "then", "given", "user", "system", "with", "for", "in",
         "on", "that", "be", "are", "test", "tests", "by", "as", "or", "its", "their", "shall", "should"}
_ERROR_WORDS = re.compile(r"\b(invalid|error|reject|rejected|not found|unknown|missing|empty|fail|fails|refuse|non-zero|"
                          r"nonzero|denied|exceed|exceeds|negative|too long|duplicate|unauthori[sz]ed|forbidden|conflict)\b", re.I)


def _stems(text: str) -> set[str]:
    words = re.findall(r"[a-z][a-z0-9]+", text.lower().replace("_", " "))
    return {w[:6] for w in words if w not in _STOP and len(w) > 2}


def env_vars(sources: dict[str, str]) -> list[str]:
    """Environment variables the application reads: os.environ.get("X"), os.getenv("X"), os.environ["X"]."""
    found: set[str] = set()
    for path, text in sources.items():
        if not path.endswith(".py") or path.startswith("tests/"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        constants = {n.targets[0].id: n.value.value for n in tree.body if isinstance(n, ast.Assign) and len(n.targets) == 1
                     and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)}

        def literal(node: ast.AST) -> str | None:
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                return node.value
            if isinstance(node, ast.Name):
                return constants.get(node.id)
            return None

        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and node.args:
                func = node.func
                text_func = ast.unparse(func)
                if text_func in ("os.environ.get", "os.getenv", "environ.get", "getenv"):
                    name = literal(node.args[0])
                    if name:
                        found.add(name)
            if isinstance(node, ast.Subscript) and ast.unparse(node.value) in ("os.environ", "environ"):
                name = literal(node.slice)
                if name:
                    found.add(name)
    return sorted(found)


def entry_facts(design: DesignModel, manifest: CodeManifest, sources: dict[str, str]) -> EntryPointEvidence:
    pkg = package_name(design)
    interface = design.tech_stack.interface
    module = manifest.entrypoint.split(":")[0] if manifest.entrypoint else pkg
    if interface == "cli":
        run = f"python -m {pkg}" if f"{pkg}/__main__.py" in sources else f"python -m {module}"
    else:
        run = f"HTTP client on {manifest.entrypoint or pkg}"
    return EntryPointEvidence(interface=interface, run_command=run, env_vars=env_vars(sources))


def analyze(requirements: RequirementsDoc | None, design: DesignModel | None, manifest: CodeManifest | None,
            sources: dict[str, str], report: TestReport | None, code_version: int,
            mutation: MutationReport | None = None) -> TestQualityReport:
    result = TestQualityReport()
    if requirements is None or design is None or manifest is None:
        result.summary = "No generated code and tests yet."
        return result
    tests = {f.path: sources[f.path] for f in manifest.files if f.kind == "test" and f.path in sources}
    by_req: dict[str, list[str]] = {}
    by_crit: dict[str, list[str]] = {}
    facts: dict[str, Any] = {}
    for path, text in tests.items():
        for name, rids in requirement_markers(text).items():
            for rid in rids:
                by_req.setdefault(rid, []).append(f"{path}::{name}")
        for name, crits in criterion_markers(text).items():
            for crit in crits:
                by_crit.setdefault(crit, []).append(f"{path}::{name}")
        for name, f in test_facts(text).items():
            facts[f"{path}::{name}"] = f

    from .failures import could_not_run
    from .preflight import local_roots
    local = local_roots(list(sources))
    outcomes: dict[str, str] = {}
    for case in report.cases if report else []:
        # "blocked": the test failed before it reached the behaviour (environment / setup); not evidence against it
        outcomes[case.id] = "blocked" if could_not_run(case, local) else case.outcome
    current = report is not None and report.code_version == code_version

    def results_of(test_ids: list[str]) -> dict[str, str]:
        found: dict[str, str] = {}
        rank = {"failed": 0, "error": 0, "blocked": 1, "skipped": 2, "passed": 3}
        for t in test_ids:
            for cid, o in outcomes.items():
                if cid == t or cid.startswith(t + "["):
                    if t not in found or rank.get(o, 2) < rank.get(found[t], 2):
                        found[t] = o
        return found

    def status_of(test_ids: list[str]) -> str:
        if not test_ids:
            return "no_test"
        seen = list(results_of(test_ids).values())
        if not seen or all(o == "skipped" for o in seen):
            return "not_run"
        if not current:
            return "stale"
        if any(o in ("failed", "error") for o in seen):
            return "failed"
        if any(o == "blocked" for o in seen):
            return "blocked"
        return "passed"

    for req in requirements.requirements:
        linked = by_req.get(req.id, [])
        # wording-based fallback: each linked test goes to the criterion it shares most words with (needs 2+)
        inferred: dict[int, list[str]] = {}
        for test in linked:
            tokens = _stems(test.split("::")[-1])
            scores = [len(tokens & _stems(c)) for c in req.acceptance_criteria]
            if scores and max(scores) >= 2 and scores.count(max(scores)) == 1:
                inferred.setdefault(scores.index(max(scores)) + 1, []).append(test)
        for i, text in enumerate(req.acceptance_criteria, 1):
            marked = by_crit.get(f"{req.id}#{i}", [])
            tests_i, mapping = (marked, "marker") if marked else (inferred.get(i, []), "inferred" if inferred.get(i) else "none")
            result.criteria.append(CriterionCoverage(requirement_id=req.id, index=i, text=text, tests=sorted(tests_i),
                                                     mapping=mapping, status=status_of(tests_i),  # type: ignore[arg-type]
                                                     results=results_of(tests_i)))
    result.by_marker = sum(c.mapping == "marker" for c in result.criteria)
    result.inferred = sum(c.mapping == "inferred" for c in result.criteria)

    # Entry point: is the application exercised the way a user runs it?
    entry = entry_facts(design, manifest, sources)
    pkg = package_name(design)
    reaching = []
    for tid, f in facts.items():
        if entry.interface == "cli":
            if (f.runs_process and (f.runs_module.split(".")[0] == pkg or pkg in f.names)) or (f.calls_main and "__main__" in f.names):
                reaching.append((tid, f))
        elif f.http_client:
            reaching.append((tid, f))
    entry.exercised = bool(reaching)
    entry.via = sorted(t for t, _ in reaching)[:12]
    entry.exit_codes = any(f.checks_exit_code for _, f in reaching)
    entry.output = any(f.checks_output for _, f in reaching)
    entry.error_paths = any(f.expects_error for _, f in reaching)
    entry.persistence_across_runs = any(f.process_runs >= 2 for _, f in reaching)
    entry.http_status = any(f.checks_status for _, f in reaching)
    result.entry = entry

    gaps: list[QualityGap] = []
    reqs = {r.id: r for r in requirements.requirements}
    for c in result.criteria:
        req = reqs[c.requirement_id]
        if c.status == "no_test":
            severity = "high" if req.type == "functional" and req.priority == "must" else "medium" if req.type == "functional" else "low"
            gaps.append(QualityGap(kind="criterion_untested", severity=severity, requirement_id=c.requirement_id, criterion=c.index,  # type: ignore[arg-type]
                                   detail=f"{c.requirement_id} criterion {c.index} has no test that is marked for it"
                                          + (" or clearly matches its wording" if not by_crit else "") + f": “{c.text}”"))
        elif c.status == "failed":
            gaps.append(QualityGap(kind="criterion_failing", severity="high", requirement_id=c.requirement_id, criterion=c.index,
                                   detail=f"{c.requirement_id} criterion {c.index}: a test for it fails."))
    if entry.interface in ("cli", "api", "web"):
        if not entry.exercised:
            how = "run as a process (`" + entry.run_command + "`)" if entry.interface == "cli" else "called through an HTTP client"
            gaps.append(QualityGap(kind="entry_point_untested", severity="high",
                                   detail=f"No test starts the application the way a user does: nothing is {how}. "
                                          "Argument parsing, wiring and exit codes are unverified."))
        else:
            if entry.interface == "cli" and not entry.exit_codes:
                gaps.append(QualityGap(kind="exit_codes_untested", severity="medium",
                                       detail="Tests run the CLI but never assert its exit code."))
            if entry.interface != "cli" and not entry.http_status:
                gaps.append(QualityGap(kind="http_status_untested", severity="medium",
                                       detail="Tests call the API but never assert an HTTP status code."))
            error_reqs = [r.id for r in requirements.requirements if any(_ERROR_WORDS.search(c) for c in r.acceptance_criteria)]
            if error_reqs and not entry.error_paths:
                gaps.append(QualityGap(kind="error_path_untested", severity="medium",
                                       detail="Requirements describe error behaviour (" + ", ".join(error_reqs[:5]) + "), but no "
                                              "test at the entry point expects an error (non-zero exit / 4xx status)."))
        persistent = [r.id for r in requirements.requirements if re.search(r"\b(persist|restart|next time|saved|survive)", r.statement + " ".join(r.acceptance_criteria), re.I)]
        if entry.interface == "cli" and persistent and not entry.persistence_across_runs:
            gaps.append(QualityGap(kind="persistence_untested", severity="medium",
                                   detail="Persistence (" + ", ".join(persistent[:4]) + ") is never checked across two separate "
                                          "runs of the program" + (f" (it reads {', '.join(entry.env_vars)})" if entry.env_vars else "") + "."))
    if mutation is not None and mutation.code_version == code_version:
        for m in mutation.mutants:
            if m.outcome == "survived" and m.verdict != "equivalent":
                gaps.append(QualityGap(kind="mutant_survived", severity="medium", location=f"{m.file}:{m.line}",
                                       requirement_id=(m.affects[0] if m.affects else ""),
                                       detail=f"{m.operator} in {m.function or m.file} survived: {m.hint or 'no test noticed the change'}"))
    order = {"high": 0, "medium": 1, "low": 2}
    result.gaps = sorted(gaps, key=lambda g: (order[g.severity], g.kind, g.requirement_id, g.criterion))
    covered = sum(c.status == "passed" for c in result.criteria)
    result.summary = (f"{covered} of {len(result.criteria)} acceptance criteria have a passing test"
                      + (f" ({result.inferred} mapped by wording only)" if result.inferred else "")
                      + ("; the entry point is exercised" if entry.exercised else "; the entry point is never exercised")
                      + f"; {len(result.gaps)} gap(s).")
    return result


def enclosing(source: str, line: int) -> str:
    """'Class.method' / 'function' containing a line, '' at module level."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ""
    best = ""

    def walk(body: list[ast.stmt], prefix: str) -> None:
        nonlocal best
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                end = getattr(node, "end_lineno", node.lineno)
                if node.lineno <= line <= end:
                    name = f"{prefix}{node.name}"
                    if not isinstance(node, ast.ClassDef):
                        best = name
                    walk(node.body, f"{name}.")

    walk(tree.body, "")
    return best


def affected_requirements(design: DesignModel, function: str) -> list[str]:
    """Requirement ids the design attaches to the method (or its class) that contains the mutated code."""
    parts = function.split(".")
    classes = {c.name: c for c in design.classes}
    if parts and parts[0] in classes:
        cls = classes[parts[0]]
        method = next((m for m in cls.methods if len(parts) > 1 and m.name == parts[1]), None)
        return sorted(set(method.requirement_ids if method and method.requirement_ids else cls.requirement_ids))
    return []
