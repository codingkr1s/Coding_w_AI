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
from ..models.testing import FailureGroup, PreflightReport, RequirementState, TestAnalysis

_FRAME = re.compile(r"^(?P<file>[^\s:][^:]*\.py):(?P<line>\d+): in (?P<func>\S+)", re.M)
_EXC = re.compile(r"^E\s+(?P<type>[A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt|Warning|Failed)|AssertionError|assert\b)(?::\s*(?P<msg>.*))?", re.M)
_MSG_EXC = re.compile(r"(?P<type>[A-Za-z_][\w.]*(?:Error|Exception))(?::\s*(?P<msg>.*))?")
_MODULE = re.compile(r"No module named '([^']+)'")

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
             else "collection" if "collect" in msg.lower() or case.outcome == "error" and not case.name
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
        if not file.startswith("tests/") and "site-packages" not in file and not file.startswith(("/usr", "<")):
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

    if ev.phase == "collection":
        return Classified(f"collection:{ev.exc_type}:{normalise(ev.message)}", "infrastructure", "Tests could not be collected",
                          f"pytest could not import the test module: {ev.exc_type}: {ev.message[:160]}", "high", facts,
                          "Fix the test module (syntax or import), then run again.", "review_tests")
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
        return Classified(f"assertion:{case.id}", "assertion", f"Expectation not met: {case.name}",
                          f"The application ran, but the result differs from what the test expects. {ev.message[:220]}",
                          "high" if ev.exc_type else "medium", facts, "Check whether the code or the expectation is wrong.",
                          "diagnose_code", certainty="likely" if ev.exc_type else "possible")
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
            current_code_version: int = 0, requirement_ids: list[str] | None = None) -> TestAnalysis:
    from .preflight import local_roots
    local = local_roots(files)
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
    analysis = TestAnalysis(
        summary={"total": len(report.cases), "passed": counts["passed"], "failed": counts["failed"], "errors": counts["error"],
                 "skipped": counts["skipped"], "failed_assertions": assertions, "could_not_run": could_not_run,
                 "affected": counts["failed"] + counts["error"], "groups": len(ordered),
                 "shared_causes": sum(g.sharing == "shared" for g in ordered),
                 "probable_shared": sum(g.sharing == "probable" for g in ordered),
                 "individual": sum(g.sharing == "individual" for g in ordered)},
        groups=ordered, stale=bool(current_code_version and report.code_version and report.code_version != current_code_version))
    analysis.requirements = requirement_states(report, category_of, requirement_ids or [], analysis.stale)
    analysis.headline = headline(analysis)
    return analysis


def requirement_states(report: TestReport, category_of: dict[str, str], requirement_ids: list[str],
                       stale: bool) -> dict[str, RequirementState]:
    """Only passing tests verify; only tests that ran and failed disprove; tests that could not run block."""
    states: dict[str, RequirementState] = {}
    for rid in requirement_ids:
        cases = [c for c in report.cases if rid in c.requirement_ids]
        if not cases:
            states[rid] = "unverified"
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
