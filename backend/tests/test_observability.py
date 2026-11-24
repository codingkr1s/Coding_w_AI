"""Scenarios 17, 18 and 20: operation outcome vs completion, scoped evidence metrics, state after a reconnect."""

from __future__ import annotations

import time

import pytest

from wingman.models.code import DeployCheck, DeploymentSpec, DeployReport
from wingman.orchestrator import Orchestrator
from wingman.outcomes import operation_result
from wingman.store import EventBus, ProjectStore
from wingman.tools.plantuml import PlantUMLRenderer

from test_lifecycle import project_with_tests
from test_workflow import run


@pytest.fixture
def orch(settings, router):
    settings.allow_unsandboxed = True
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router,
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))


SPEC = DeploymentSpec(entrypoint="reserve", kind="cli", port=0, health_path="", env_vars=[], env_defaults=[],
                      data_dir="/data", smoke_command="court list")


def test_a_completed_validation_that_found_a_startup_failure_is_not_a_success(orch):
    project = orch.store.create("Deploy", "d")
    started = time.time()
    project.write("deploy", DeployReport(spec=SPEC, checks=[
        DeployCheck(name="docker build", status="passed"),
        DeployCheck(name="container starts and answers", status="failed", detail="sqlite3.OperationalError")]),
        agent="devops", summary="validated: verified=False")
    result = operation_result(project, "validating deployment", started)
    assert result == {"ok": False, "text": "Image built; the application failed to start", "screen": "deploy"}
    # an older report (written before this operation) is never presented as this operation's result
    assert operation_result(project, "validating deployment", time.time() + 10) is None
    assert operation_result(project, "generating code", started) is None


async def test_the_operation_event_carries_the_test_result(orch):
    project = await project_with_tests(orch)
    await run(orch, project, lambda: orch.run_tests(project.id))
    op = [e for e in project.events(limit=5000) if e.get("type") == "operation" and e.get("label") == "running tests"
          and e.get("status") != "started"][-1]
    assert op["status"] == "completed" and op["result"]["screen"] == "tests"
    assert "passed" in op["result"]["text"] and op["result"]["ok"] is True


async def test_evidence_metrics_state_their_scope_and_versions(orch):
    project = await project_with_tests(orch)
    ev = orch.evidence_of(project)
    req = ev["requirements"]
    assert req["functional"] + req["non_functional"] == req["total"]
    assert {"criteria", "criteria_with_passing_evidence"} <= set(req)
    assert ev["tests"]["currency"]["state"] in ("current", "equivalent")
    assert ev["scope"] == "project" and "showcase" not in ev


async def test_state_after_reconnect_has_no_job_and_keeps_evidence(orch):
    project = await project_with_tests(orch)
    meta = project.meta()
    assert meta.job is None and not orch.is_busy(project.id)
    assert orch.verification_of(project)["tests"]["ok"]


def test_old_operations_get_a_derived_result_from_the_version_they_wrote():
    from wingman.outcomes import backfill_results
    events = [{"type": "operation", "op": "a", "status": "started", "label": "validating deployment", "ts": 100.0},
              {"type": "operation", "op": "a", "status": "completed", "label": "validating deployment", "ts": 160.0},
              {"type": "operation", "op": "b", "status": "started", "label": "validating deployment", "ts": 300.0},
              {"type": "operation", "op": "b", "status": "completed", "label": "validating deployment", "ts": 310.0}]
    history = [{"artefact": "deploy", "version": 2, "ts": 150.0, "summary": "validated: verified=False"}]
    out = backfill_results(events, history)
    assert out[1]["result"]["ok"] is False and out[1]["result"]["derived"] is True
    assert "result" not in out[3]                       # no version written in its window: no result, never a guess
