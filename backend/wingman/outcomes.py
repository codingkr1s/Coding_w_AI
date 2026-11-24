"""What an operation found, separate from whether it ran to completion (deterministic, read from the artefacts).

"validating deployment" can complete without error and still find that the container does not start; "running tests"
can complete and report 56 failures. Activity shows both: the operation's status (completed / failed / budget) and,
here, its result. Only artefacts written by this operation are read (history entry at or after its start); otherwise
there is no result, never a guessed one.
"""

from __future__ import annotations

from typing import Any

from .models.code import DeployReport, TestReport
from .models.testing import PreflightReport
from .models.verification import MutationReport
from .store import Project

_ARTEFACT = {"validating deployment": "deploy", "repairing deployment": "deploy", "running tests": "testrun",
             "running mutation tests": "mutation", "checking the test environment": "preflight",
             "preparing the test environment": "preflight"}


def _written_since(project: Project, artefact: str, started: float) -> bool:
    return any(h.get("artefact") == artefact and h.get("ts", 0) >= started - 1 for h in project.history()[-60:])


def operation_result(project: Project, label: str, started: float) -> dict[str, Any] | None:
    artefact = _ARTEFACT.get(label)
    if artefact is None or not _written_since(project, artefact, started):
        return None
    if artefact == "deploy":
        report = project.read("deploy", DeployReport)
        return deploy_outcome(report) if report is not None else None
    return _other(project, artefact)


def deploy_outcome(report: DeployReport) -> dict[str, Any]:
    """The actual outcome of the last deployment check, e.g. "Image built; the application failed to start"."""
    if report.verified:
        return {"ok": True, "text": "Deployment verified: the image built, the container started and answered",
                "screen": "deploy"}
    checks = {c.name: c for c in report.checks}
    build, start = checks.get("docker build"), checks.get("container starts and answers")
    if build is None:
        failed = [c.name for c in report.checks if c.status == "failed"]
        return {"ok": not failed, "text": ("Static checks failed: " + ", ".join(failed)) if failed else
                "Files generated; not built yet", "screen": "deploy"}
    if build.status == "unavailable":
        return {"ok": False, "text": "Not verified: Docker is unavailable", "screen": "deploy"}
    if build.status == "failed":
        return {"ok": False, "text": "The image did not build", "screen": "deploy"}
    if start is not None and start.status == "failed":
        return {"ok": False, "text": "Image built; the application failed to start", "screen": "deploy"}
    return {"ok": False, "text": "Not verified", "screen": "deploy"}


def _other(project: Project, artefact: str) -> dict[str, Any] | None:
    if artefact == "testrun":
        report = project.read("testrun", TestReport)
        if report is None:
            return None
        if not report.cases:
            return {"ok": False, "text": "No test ran" + (f": {report.error[:140]}" if report.error else ""), "screen": "tests"}
        c = report.counts
        bad = c["failed"] + c["error"]
        text = f"{c['passed']} passed" + (f", {bad} did not pass" if bad else "") + (f", {c['skipped']} skipped" if c["skipped"] else "")
        return {"ok": report.ok, "text": text + f" (code v{report.code_version})", "screen": "tests"}
    if artefact == "mutation":
        report = project.read("mutation", MutationReport)
        if report is None:
            return None
        if report.error or not report.mutants:
            return {"ok": False, "text": "Not measured" + (f": {report.error[:140]}" if report.error else ""), "screen": "verification"}
        return {"ok": report.survived == 0, "text": f"{report.killed} of {len(report.mutants)} injected defects caught, "
                                                    f"{report.survived} survived", "screen": "verification"}
    report = project.read("preflight", PreflightReport)
    if report is None:
        return None
    return {"ok": report.ok, "text": "The test environment can run the application" if report.ok else
            f"{len(report.blocking)} blocking issue(s) in the test environment", "screen": "tests"}


def backfill_results(events: list[dict[str, Any]], history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Operations recorded before results were kept: derive the result from the artefact version the operation wrote
    (its history summary, e.g. "validated: verified=False"), marked as derived. Nothing is guessed: without a matching
    history entry the operation keeps no result."""
    started = {e["op"]: e["ts"] for e in events if e.get("type") == "operation" and e.get("status") == "started" and e.get("op")}
    out = []
    for e in events:
        if (e.get("type") != "operation" or e.get("status") != "completed" or "result" in e
                or e.get("label") not in _ARTEFACT or e.get("op") not in started):
            out.append(e)
            continue
        artefact = _ARTEFACT[e["label"]]
        entries = [h for h in history if h.get("artefact") == artefact and started[e["op"]] - 1 <= h.get("ts", 0) <= e["ts"] + 1]
        summary = entries[-1].get("summary", "") if entries else ""
        result = None
        if artefact == "deploy" and "verified=" in summary:
            ok = "verified=True" in summary
            result = {"ok": ok, "text": "Deployment verified" if ok else "Deployment not verified (see Deployment for the failed check)",
                      "screen": "deploy", "derived": True}
        elif artefact == "testrun" and "ok=" in summary:
            ok = "ok=True" in summary
            result = {"ok": ok, "text": "All tests passed" if ok else "Not all tests passed", "screen": "tests", "derived": True}
        out.append({**e, "result": result} if result else e)
    return out
