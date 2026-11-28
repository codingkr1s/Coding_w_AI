"""Root causes of failing tests, from the evidence in the report (deterministic, no AI).

A pytest report lists every test separately. Fifty-two setup errors with the same `ModuleNotFoundError` are one
problem, not fifty-two. This module reads each failing test's phase (setup / call / collection), the root exception
of its traceback and the frames it passed through, assigns a category, and groups tests whose normalised failure
signature is the same:

    environment     the code could not run here: missing package, database or environment variable unavailable
    infrastructure  the test harness failed: fixture or conftest error, collection error, sandbox problem
    application     the application raised while running (in its own code)
    assertion       the application ran and the result differs from the expectation
    test_quality    the test itself is wrong: it calls something the application does not have
    unknown         no usable evidence (no traceback); never guessed

Grouping keys only contain evidence that identifies a cause (exception type, module name, the raising application
frame), never test names, line numbers, addresses or temporary paths. Assertion failures are never merged with each
other: two different expectations failing are two findings. The individual results stay in the report.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field

from ..models.code import TestCaseResult, TestReport
from ..models.code import is_collection_error
from ..models.testing import FailureGroup, PreflightReport, RequirementState, TestAnalysis

_FRAME = re.compile(r"^(?P<file>[^\s:][^:]*\.py):(?P<line>\d+): in (?P<func>\S+)", re.M)
_EXC = re.compile(r"^E\s+(?P<type>[A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt|Warning|Failed)|AssertionError|assert\b)(?::\s*(?P<msg>.*))?", re.M)
_MSG_EXC = re.compile(r"(?P<type>[A-Za-z_][\w.]*(?:Error|Exception))(?::\s*(?P<msg>.*))?")
_MODULE = re.compile(r"No module named '([^']+)'")

_CANNOT_IMPORT = re.compile(r"cannot import name '(?P<name>[\w.]+)' from '(?P<module>[\w.]+)'")
_MODULE_ATTR = re.compile(r"module '(?P<module>[\w.]+)' has no attribute '(?P<name>\w+)'")
_IN_ASSERT = re.compile(r"assert (?P<q>['\"])(?P<needle>[^'\"\n]{1,80})(?P=q) in (?P<q2>['\"])(?P<hay>[^\n]{0,400}?)(?P=q2)")

# Set by tools/sandbox.py when a test was stopped by the per-test limit or was running when the whole run was killed.
TIMEOUT_MARKS = re.compile(r"WINGMAN_(?:TEST|RUN)_TIMEOUT")
ENV_TYPES = {"OperationalError", "ConnectionRefusedError", "ConnectionError", "PermissionError", "TimeoutError"}
CONTRACT_TYPES = {"AttributeError", "TypeError", "ImportError", "NameError"}


@dataclass
class Evidence:
    phase: str                        # setup | call | teardown | collection | unknown
    exc_type: str = ""
    message: str = ""
    frames: list[tuple[str, str]] = field(default_factory=list)   # (file, function), outermost first


def evidence(case: TestCaseResult) -> Evidence:
    msg = case.message or ""
    phase = ("setup" if "on setup" in msg or "during setup" in msg else "teardown" if "teardown" in msg
             else "collection" if is_collection_error(case) or case.outcome == "error" and not case.name
             else "call" if case.outcome == "failed" else "setup" if case.outcome == "error" else "unknown")
    tb = case.traceback or ""
    frames = [(m.group("file").replace("\\", "/"), m.group("func")) for m in _FRAME.finditer(tb)]
    found = list(_EXC.finditer(tb))
    if found:
        last = found[-1]
        exc_type, text = last.group("type"), (last.group("msg") or "").strip()
        if exc_type == "assert":
            exc_type, text = "AssertionError", last.group(0)[1:].strip()
    else:
        m = _MSG_EXC.search(msg)
        exc_type, text = (m.group("type"), (m.group("msg") or "").strip()) if m else ("", msg.strip())
    return Evidence(phase if tb or msg else "unknown", exc_type.split(".")[-1], text.strip().strip('"'), frames)


def normalise(text: str) -> str:
    """Remove what differs between runs of the same failure: addresses, numbers, temp paths, quoted values."""
    text = re.sub(r"0x[0-9a-fA-F]+", "0x?", text)
    text = re.sub(r"(/tmp|/work|[A-Za-z]:\\[^\s'\"]*|/[\w./-]*wingman-run-[\w-]+)[^\s'\"]*", "<path>", text)
    text = re.sub(r"\b\d+(\.\d+)?\b", "N", text)
    return re.sub(r"\s+", " ", text).strip()[:160]


_EMBEDDED_EXC = re.compile(r"(?:\\n|\n)(?P<type>[A-Z][\w.]*(?:Error|Exception))(?::[ ]?(?P<msg>(?:(?!\\n)[^\n'\"])*))?")


def _embedded_crash(case: TestCaseResult) -> tuple[str, str] | None:
    """A Python traceback of a process the test ran (CompletedProcess stdout/stderr shown in the assertion), as
    (exception type, message). Only when the evidence shows both a process result and an exception line."""
    text = f"{case.message}\n{case.traceback}"
    if "CompletedProcess(" not in text and "Traceback (most recent call last)" not in text:
        return None
    found = [m for m in _EMBEDDED_EXC.finditer(text) if m.group("type").split(".")[-1] != "AssertionError"]
    if not found:
        return None
    last = found[-1]
    return last.group("type").split(".")[-1], (last.group("msg") or "").strip()


def _app_frame(ev: Evidence) -> tuple[str, str] | None:
    """The innermost frame in application code (not tests, not site-packages)."""
    for file, func in reversed(ev.frames):
        if not file.startswith("tests/") and "site-packages" not in file and not file.startswith(("/usr", "<")) \
                and not file.endswith("_wingman_runner.py"):   # Wingman's runner plugin (per-test time limit)
            return file, func
    return None


@dataclass
class Classified:
    key: str
    category: str
    title: str
    explanation: str
    confidence: str
    evidence: list[str]
    remediation: str
    action: str = ""
    certainty: str = ""
    # True when the grouping key itself identifies the cause (module, raising frame); False = same message only
    deterministic_key: bool = True


def classify(case: TestCaseResult, local: set[str], preflight: PreflightReport | None = None) -> Classified:
    ev = evidence(case)
    where = _app_frame(ev)
    if not ev.exc_type and not case.traceback:
        return Classified(f"no-evidence:{case.outcome}", "unknown", "Failed without a traceback",
                          "The report has no traceback for these tests, so the cause cannot be determined from evidence.",
                          "low", [f"outcome {case.outcome}", f"message: {case.message[:120] or '(none)'}"],
                          "Open the run output, or run the tests again to get a traceback.", certainty="unclear",
                          deterministic_key=False)
    facts = [f"phase: {ev.phase}", f"exception: {ev.exc_type or 'unknown'}"]

    if TIMEOUT_MARKS.search(case.message + "\n" + case.traceback):
        # The test never returned (tools/sandbox.py stopped it). Neither side is presumed wrong: an endless loop or a
        # blocking call in the code, or a test that calls something meant to run forever (a background loop, a server).
        stuck = f"{where[0]}::{where[1]}" if where else ""
        return Classified(f"timeout:{case.id}", "unknown", f"Did not finish in time: {case.name}",
                          f"The test was still running after {case.duration:.0f}s and was stopped"
                          + (f" while it was in {stuck}" if stuck else "") + ". Either the code it runs never returns "
                          "(an endless loop, a call that blocks), or the test calls something that is meant to run "
                          "forever, such as a background loop or a server, instead of one bounded step of it.",
                          "high", facts + ["did not finish within the time limit"] + ([f"stopped in {stuck}"] if stuck else []),
                          "Check whether the code the test calls is meant to return. If it is a long-running loop by "
                          "design, test one bounded step of it; if it should end, fix the loop.", "diagnose_code",
                          certainty="confirmed")

    if ev.exc_type in ("ModuleNotFoundError", "ImportError") and (m := _MODULE.search(ev.message or case.message)):
        module = m.group(1)
        root = module.split(".")[0]
        if root in local:
            return Classified(f"missing-local-module:{module}", "application", f"Project module not found: {module}",
                              f"The code imports {module}, which is part of the project but does not exist.", "high",
                              facts + [f"'{root}' is a project package"], "Generate or restore the missing module.", "open_code")
        if root in sys.stdlib_module_names:
            return Classified(f"stdlib-module:{module}", "environment", f"Standard-library module unavailable: {module}",
                              f"{module} belongs to Python's standard library but is missing in the test environment "
                              "(wrong Python version or a stripped image).", "medium", facts, "Check the sandbox's Python version.")
        issue = next((i for i in (preflight.issues if preflight else []) if i.module == root), None)
        declared = issue is not None and issue.kind == "not_installed"
        explanation = (f"The application imports {root}"
                       + (f" (package {issue.distribution})" if issue and issue.distribution else "")
                       + (", requirements.txt declares it, but the test environment does not have it installed." if declared
                          else ", but requirements.txt does not declare it and the test environment does not have it."
                          if issue and issue.kind == "not_declared"
                          else ", but it is not installed in the test environment."))
        action = "prepare_environment" if declared else "declare_dependency" if issue and issue.kind == "not_declared" else ""
        return Classified(f"missing-module:{root}", "environment", f"Missing dependency: {root}", explanation, "high",
                          facts + [f"No module named '{module}'"] + ([f"preflight: {issue.kind.replace('_', ' ')}"] if issue else []),
                          "Prepare the test environment with the declared dependencies, then run the tests again."
                          if declared else "Declare the package in requirements.txt, prepare the environment and run again."
                          if action else "Find out which package provides it and declare it in requirements.txt.", action)

    if ev.phase == "collection" or is_collection_error(case):
        module = collected_module(case)
        text = f"{ev.message}\n{case.message}\n{case.traceback}"
        missing = _CANNOT_IMPORT.search(text) or _MODULE_ATTR.search(text)
        if missing and missing.group("module").split(".")[0] in local:
            name, source = missing.group("name"), missing.group("module")
            return Classified(f"collection:missing-symbol:{source}:{name}", "infrastructure",
                              f"Test collection failed: {source} does not provide {name}",
                              f"pytest could not import {module or 'a test module'}: it imports {name} from {source}, and "
                              f"{source} no longer provides it. No test of that module ran. The test module is where the "
                              f"error surfaced; the module expected to provide {name} is {source}.", "high",
                              facts + [f"{name} missing from {source}"],
                              f"Look at {source}: restore {name} (a repair may have removed or renamed it), or correct the "
                              "import if the design renamed it on purpose. Then run the tests again.", "open_code",
                              certainty="confirmed")
        return Classified(f"collection:{ev.exc_type}:{normalise(ev.message)}", "infrastructure", "Test collection failed",
                          f"pytest could not import {module or 'a test module'}: {ev.exc_type}: {ev.message[:160]}. No test "
                          "of that module ran.", "high", facts,
                          "Fix the import or syntax problem the traceback shows, then run again.", "review_tests",
                          certainty="confirmed")
    if ev.exc_type in ENV_TYPES or (ev.exc_type == "KeyError" and "environ" in case.traceback):
        return Classified(f"environment:{ev.exc_type}:{normalise(ev.message)}", "environment",
                          f"Likely environment problem: {ev.exc_type}", f"{ev.exc_type}: {ev.message[:200]}. This kind of "
                          "error usually comes from the environment (a path, a service, a variable), but the code may also "
                          "build the wrong path.", "medium",
                          facts, "Check database paths, environment variables and services the code expects.",
                          certainty="likely", deterministic_key=False)

    if ev.phase in ("setup", "teardown"):
        if where:   # the fixture ran application code, which raised
            # Same key as the same error raised during a test body: one defect, wherever a test first hits it.
            return Classified(f"app-error:{ev.exc_type}:{where[0]}:{where[1]}:{normalise(ev.message)}", "application",
                              f"The application fails while starting: {ev.exc_type} in {where[0]}",
                              f"Setting up the tests runs {where[0]} ({where[1]}), which raises {ev.exc_type}: {ev.message[:200]}",
                              "high", facts + [f"raised in {where[0]}::{where[1]}"],
                              "Fix the application code at the raising location.", "diagnose_code")
        fixture = next((f for f, _ in reversed(ev.frames) if f.startswith("tests/")), "a fixture")
        return Classified(f"fixture:{fixture}:{ev.exc_type}:{normalise(ev.message)}", "infrastructure",
                          f"Test fixture fails: {ev.exc_type}", f"The fixture in {fixture} raises {ev.exc_type}: {ev.message[:200]}",
                          "high", facts + [f"raised in {fixture}"], "Fix the fixture; the tests behind it never ran.", "review_tests")

    crash = _embedded_crash(case) if ev.exc_type in ("AssertionError", "") else None
    if crash is not None:
        # The test started the application as a process and asserted on its result; the process itself crashed with a
        # Python traceback. Every test that hits the same crash has the same cause (the same exception text from the
        # application), so they form one group instead of one "expectation not met" per test.
        exc_type, message = crash
        missing = _MODULE.search(message)
        if exc_type in ("ModuleNotFoundError", "ImportError") and missing and missing.group(1).split(".")[0] not in local:
            root = missing.group(1).split(".")[0]
            return Classified(f"missing-module:{root}", "environment", f"Missing dependency: {root}",
                              f"The application process could not import {root}; it is not installed in the test "
                              "environment.", "high", facts + [f"No module named '{missing.group(1)}'"],
                              "Declare the package in requirements.txt, prepare the environment and run again.")
        return Classified(f"app-crash:{exc_type}:{normalise(message)}", "application",
                          f"The application crashes when started: {exc_type}",
                          f"The tests start the application as a process; it exits with a Python traceback before it can "
                          f"do what the test checks: {exc_type}: {message[:220]}. One defect, not one per test.",
                          "high", facts + ["traceback of the application process in the assertion",
                                           f"{exc_type}: {message[:160]}"],
                          "Fix the application code that raises this (often wiring in the entry point); the tests are "
                          "probably right.", "diagnose_code")
    if ev.exc_type == "AssertionError" or ev.exc_type == "":
        hint = layout_hint(case)
        return Classified(f"assertion:{case.id}", "assertion", f"Expectation not met: {case.name}",
                          f"The application ran, but the result differs from what the test expects. {ev.message[:220]}",
                          "high" if ev.exc_type else "medium", facts + ([f"hint: {hint}"] if hint else []),
                          "Check whether the code or the expectation is wrong" + (" (the hint suggests the test may assume "
                          "a layout the requirement does not prescribe)." if hint else "."),
                          "diagnose_code", certainty="possible" if hint else "likely" if ev.exc_type else "possible")
    if where:
        return Classified(f"app-error:{ev.exc_type}:{where[0]}:{where[1]}:{normalise(ev.message)}", "application",
                          f"{ev.exc_type} in {where[0]}", f"{where[1]}() raises {ev.exc_type}: {ev.message[:200]}", "high",
                          facts + [f"raised in {where[0]}::{where[1]}"], "Fix the application code at the raising location.",
                          "diagnose_code")
    if ev.exc_type in CONTRACT_TYPES:
        # Raised in the test body. That alone does not show the test is wrong: "'NoneType' object has no attribute"
        # usually means the application RETURNED None where the test expected an object (an application defect just
        # as often as a test defect).
        if "NoneType" in ev.message:
            return Classified(f"test-none:{ev.exc_type}:{normalise(ev.message)}", "unknown",
                              f"A value the test used was None ({ev.exc_type})",
                              f"The test failed with {ev.exc_type}: {ev.message[:200]}. A call the test made returned None. "
                              "Either the application returns None where it should return a result (application "
                              "defect), or the test expects a value it should not. The evidence does not decide which.",
                              "low", facts + ["raised in the test body", "a value was None"],
                              "Look at which call returned None and compare it with the design's contract.",
                              "diagnose_code", certainty="possible", deterministic_key=False)
        return Classified(f"test-contract:{ev.exc_type}:{normalise(ev.message)}", "test_quality",
                          f"Possible test/contract mismatch: {ev.exc_type}",
                          f"The error is raised in the test itself ({ev.exc_type}: {ev.message[:200]}). The test may "
                          "assume an API the application does not have, or the application may be missing it. Compare "
                          "both with the design.", "medium", facts + ["raised in the test body"],
                          "Compare the test with the design's contract.", "review_tests", certainty="possible",
                          deterministic_key=False)
    return Classified(f"error:{ev.exc_type}:{normalise(ev.message)}", "unknown", f"{ev.exc_type} during the test",
                      f"{ev.exc_type}: {ev.message[:200]}", "low", facts, "Open the traceback.", certainty="unclear",
                      deterministic_key=False)


def collected_module(case: TestCaseResult) -> str:
    """The test module pytest failed to import, as a path ("tests/unit/test_formatter.py"), or ""."""
    if case.file:
        return case.file
    name = case.name or case.id.split("::")[-1]
    if re.fullmatch(r"[\w.]+", name) and "." in name:
        return name.replace(".", "/") + ".py"
    m = re.search(r"(tests/[\w/]+\.py)", case.traceback or "")
    return m.group(1) if m else ""


def layout_hint(case: TestCaseResult) -> str:
    """The asserted text exists in the evidence, but not in the part the test checked (e.g. on another line). A reason
    to question the test's assumption, never proof: the requirement decides whether the layout is prescribed."""
    text = f"{case.message}\n{case.traceback}"
    m = _IN_ASSERT.search(text)
    if not m:
        return ""
    needle, hay = m.group("needle"), m.group("hay")
    if needle in hay:
        return ""
    rest = text[:m.start()] + text[m.end():] + "\n" + (case.output or "")
    rest = rest.replace(f"'{needle}'", "").replace(f'"{needle}"', "")   # the needle quoted in the assertion itself
    if needle not in rest:
        return ""
    return (f"'{needle}' appears in the program's output, but not in the part the test checks ('{hay[:60]}'). The test "
            "may assume a layout (e.g. one line per task) that the requirement does not prescribe.")


def _locations(c: "Classified", case: TestCaseResult, ev: "Evidence", files: set[str]) -> list[dict]:
    """Where to look, by role. A path is offered as existing only if it is one of the project's files."""
    out: list[dict] = []

    def add(role: str, path: str, symbol: str = "") -> None:
        path = path.replace("\\", "/")
        while path.startswith("./"):
            path = path[2:]
        if path and not any(o["role"] == role and o["path"] == path for o in out):
            out.append({"role": role, "path": path, "symbol": symbol, "exists": path in files})

    def module_path(module: str) -> str:
        base = module.replace(".", "/")
        return next((p for p in (f"{base}.py", f"{base}/__init__.py") if p in files), f"{base}.py")

    if c.key.startswith("collection:"):
        add("observed", collected_module(case))
        if c.key.startswith("collection:missing-symbol:"):
            _, _, source, name = c.key.split(":", 3)
            add("expected_source", module_path(source), name)
    elif c.key.startswith("missing-local-module:"):
        add("observed", case.file)
        add("expected_source", module_path(c.key.split(":", 1)[1]))
    else:
        add("observed", case.file)
        where = _app_frame(ev)
        if where:
            add("raising", where[0], where[1])
        text = f"{case.message}\n{case.traceback}"
        missing = _CANNOT_IMPORT.search(text) or _MODULE_ATTR.search(text)
        if missing:
            add("expected_source", module_path(missing.group("module")), missing.group("name"))
    return out


def could_not_run(case: TestCaseResult, local: set[str]) -> bool:
    """The test never reached the behaviour it checks (environment or test-harness failure)."""
    return case.outcome in ("failed", "error") and classify(case, local).category in ("environment", "infrastructure")


def outcome_status(cases: list[TestCaseResult], local: set[str]) -> str:
    """verified | failing | blocked | not_run for the cases linked to one requirement (one latest, current run)."""
    bad = [c for c in cases if c.outcome in ("failed", "error")]
    if any(not could_not_run(c, local) for c in bad):
        return "failing"
    if bad:
        return "blocked"
    return "verified" if cases and all(c.outcome == "passed" for c in cases) else "not_run"


ORDER = {"environment": 0, "infrastructure": 1, "application": 2, "test_quality": 3, "assertion": 4, "unknown": 5}
BLOCKED = {"environment": "blocked_environment", "infrastructure": "blocked_infrastructure"}


def _rank(group: FailureGroup, affected: int) -> tuple:
    """Which cause to show first. A blocker of the run itself (stopped run, tests that cannot be collected) or an
    environment/setup problem that hits a real share of the failures comes first: nothing else can be judged before
    it is fixed. Otherwise the cause that explains the most tests leads (one application crash behind 84 failures
    outranks an isolated, probably secondary error), then the category order, then the key (stable)."""
    size = len(group.test_ids)
    critical = group.key.startswith(("run:", "collection:")) or (
        group.category in BLOCKED and size >= max(2, affected / 4))
    return (0 if critical else 1, -size, ORDER[group.category], group.key)


def analyse(report: TestReport, files: list[str], preflight: PreflightReport | None = None,
            current_code_version: int = 0, requirement_ids: list[str] | None = None,
            previous: tuple[int, int] | None = None) -> TestAnalysis:
    """`previous`: (tests collected, testrun version) of the latest earlier run that collected tests, shown next to a
    collection failure so a lost module is never mistaken for a smaller suite."""
    from .preflight import local_roots
    local = local_roots(files)
    known = set(files)
    groups: dict[str, FailureGroup] = {}
    category_of: dict[str, str] = {}
    for case in report.cases:
        if case.outcome not in ("failed", "error"):
            continue
        c = classify(case, local, preflight)
        category_of[case.id] = c.category
        g = groups.get(c.key)
        if g is None:
            g = groups[c.key] = FailureGroup(
                key=c.key, category=c.category, title=c.title, explanation=c.explanation, confidence=c.confidence,  # type: ignore[arg-type]
                evidence=c.evidence, representative=case.id, traceback=case.traceback, remediation=c.remediation,
                action=c.action, ai_needed=c.action == "diagnose_code",  # type: ignore[arg-type]
                certainty=(c.certainty or {"high": "confirmed", "medium": "likely", "low": "possible"}[c.confidence]),  # type: ignore[arg-type]
                changes_files=c.action in ("declare_dependency", "diagnose_code"),
                needs_approval=c.action in ("prepare_environment", "declare_dependency", "diagnose_code"))
        g.test_ids.append(case.id)
        if len(g.test_ids) > 1:
            g.sharing = "shared" if c.deterministic_key else "probable"
        ph = evidence(case).phase
        g.phases[ph] = g.phases.get(ph, 0) + 1
        for f, _ in evidence(case).frames:
            if f not in g.files and "site-packages" not in f and not f.startswith(("/usr", "<")):
                g.files.append(f)
        g.requirement_ids = sorted(set(g.requirement_ids) | set(case.requirement_ids))
        for loc in _locations(c, case, evidence(case), known):
            if not any(l["role"] == loc["role"] and l["path"] == loc["path"] for l in g.locations):
                g.locations.append(loc)
        hint = layout_hint(case) if c.category == "assertion" else ""
        if hint and hint not in g.hints:
            g.hints.append(hint)
    # The run itself stopped (timeout, killed for memory): a cause of its own, even if junit lists no failing test.
    if report.error and re.search(r"timed out|killed|memory limit", report.error, re.I):
        timeout = "timed out" in report.error.lower()
        groups["run:" + ("timeout" if timeout else "killed")] = FailureGroup(
            key="run:" + ("timeout" if timeout else "killed"), category="infrastructure",
            title="The test run was stopped " + ("by the time limit" if timeout else "by the sandbox"),
            explanation=report.error + " Tests that had not finished have no result.", confidence="high",
            evidence=[report.error], remediation="Look for tests that wait for input, the network or an endless loop; "
            "the sandbox has no network.", action="review_tests", certainty="confirmed")
    ordered = sorted(groups.values(), key=lambda g: _rank(g, sum(len(x.test_ids) for x in groups.values())))

    counts = report.counts
    could_not_run = sum(len(g.test_ids) for g in ordered if g.category in BLOCKED)
    assertions = sum(1 for c in report.cases if c.outcome == "failed" and category_of.get(c.id) == "assertion")
    collection = sum(1 for c in report.cases if is_collection_error(c))
    analysis = TestAnalysis(
        summary={"total": len(report.cases) - collection, "collection_errors": collection,
                 "executed": len(report.cases) - collection - counts["skipped"],
                 "previous_collected": previous[0] if previous else 0, "previous_version": previous[1] if previous else 0,
                 "passed": counts["passed"], "failed": counts["failed"], "errors": counts["error"] - collection,
                 "skipped": counts["skipped"], "failed_assertions": assertions, "could_not_run": could_not_run,
                 "affected": counts["failed"] + counts["error"] - collection, "groups": len(ordered),
                 "shared_causes": sum(g.sharing == "shared" for g in ordered),
                 "probable_shared": sum(g.sharing == "probable" for g in ordered),
                 "individual": sum(g.sharing == "individual" for g in ordered)},
        groups=ordered, stale=bool(current_code_version and report.code_version and report.code_version != current_code_version))
    analysis.requirements = requirement_states(report, category_of, requirement_ids or [], analysis.stale, collection > 0)
    analysis.headline = headline(analysis)
    return analysis


def requirement_states(report: TestReport, category_of: dict[str, str], requirement_ids: list[str],
                       stale: bool, collection_failed: bool = False) -> dict[str, RequirementState]:
    """Only passing tests verify; only tests that ran and failed disprove; tests that could not run block. When a test
    module could not be collected, a requirement without results is not "untested": its tests may be in that module."""
    states: dict[str, RequirementState] = {}
    for rid in requirement_ids:
        cases = [c for c in report.cases if rid in c.requirement_ids]
        if not cases:
            states[rid] = "blocked_infrastructure" if collection_failed else "unverified"
            continue
        if stale:
            states[rid] = "stale"
            continue
        cats = [category_of.get(c.id, "") for c in cases if c.outcome in ("failed", "error")]
        ran_and_failed = [k for k in cats if k not in BLOCKED]
        if ran_and_failed:
            states[rid] = "failing"
        elif cats:
            states[rid] = "blocked_environment" if "environment" in cats else "blocked_infrastructure"
        elif all(c.outcome == "skipped" for c in cases):
            states[rid] = "not_run"
        else:
            states[rid] = "verified"
    return states


def headline(a: TestAnalysis) -> str:
    s = a.summary
    if s.get("collection_errors"):
        modules = s["collection_errors"]
        prev = (f" The previous run (v{s['previous_version']}) collected {s['previous_collected']} tests."
                if s.get("previous_collected") else "")
        if not s.get("total"):
            return (f"Test collection failed: pytest could not import {modules} test module{'s' if modules != 1 else ''}, "
                    f"so no test ran.{prev} {a.groups[0].title if a.groups else ''}".strip())
        return (f"Test collection failed for {modules} module{'s' if modules != 1 else ''}; {s['total']} tests of the other "
                f"modules ran: {s['passed']} passed, {s['affected']} did not pass.{prev}")
    if not s.get("total"):
        return "No test results."
    if not s["affected"] and a.groups:
        return f"{a.groups[0].title}; {s['passed']} test(s) passed before that."
    if not s["affected"]:
        return f"All {s['passed']} tests passed."
    first = a.groups[0] if a.groups else None
    text = f"{s['affected']} of {s['total']} tests did not pass"
    if first and len(first.test_ids) > 1 and first.category in BLOCKED:
        share = "all of them" if len(first.test_ids) == s["affected"] else f"{len(first.test_ids)} of them"
        text += f"; one {('environment' if first.category == 'environment' else 'test-setup')} problem explains {share}: {first.title.lower()}"
    elif first and len(first.test_ids) > 1 and first.key.startswith("app-crash:"):
        share = "all of them" if len(first.test_ids) == s["affected"] else f"{len(first.test_ids)} of them"
        text += f"; one application crash explains {share} (diagnose it before changing any test)"
    text += ". " + group_phrase(s) + "."
    return text


def group_phrase(s: dict) -> str:
    """'54 failure groups' is not '54 independent root causes': say what the grouping actually established."""
    parts = []
    if s.get("shared_causes"):
        parts.append(f"{s['shared_causes']} shared cause{'s' if s['shared_causes'] != 1 else ''} (confirmed by evidence)")
    if s.get("probable_shared"):
        parts.append(f"{s['probable_shared']} probable shared cause{'s' if s['probable_shared'] != 1 else ''} (same error text)")
    if s.get("individual"):
        parts.append(f"{s['individual']} individual failure{'s' if s['individual'] != 1 else ''} (not attributed to a shared cause)")
    n = s.get("groups", 0)
    return f"{n} failure group{'s' if n != 1 else ''}" + (": " + ", ".join(parts) if parts else "")
