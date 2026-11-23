"""Reliability: classified failures, budget exhaustion, interruption, and cheap continuation via the LLM cache.

Real: job runner, failure classification and persistence, budget enforcement, cache, restart recovery. Mocked: the
LLM (canned TaskFlow answers) and, where named, provider errors.
"""

from __future__ import annotations

import pytest

from wingman.failures import classify_failure
from wingman.llm import BudgetExceededError, LLMUnavailableError, ProviderQuotaError
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools.plantuml import PlantUMLRenderer

from test_workflow import project_with_design, run


@pytest.fixture
def orch(settings, router):
    settings.allow_unsandboxed = True
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router,
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))


@pytest.mark.parametrize("error, category, retry", [
    (BudgetExceededError("max_calls_per_project", 10, 10), "budget", False),
    (ProviderQuotaError("The OpenRouter spending limit is reached.", resets_at="2026-11-24T00:00:00Z"), "quota", False),
    (LLMUnavailableError("No model could complete this step. openrouter:x: OpenRouter refused the key (401): bad. Check OPENROUTER_API_KEY."), "auth", False),
    (LLMUnavailableError("No model could complete this step. openrouter:x: OpenRouter is temporarily unavailable (503): busy"), "provider_unavailable", True),
    (LLMUnavailableError("No model could complete this step. mock:f: no valid DesignModel after 3 attempts (x)"), "invalid_output", True),
    (LLMUnavailableError("openrouter:x: OpenRouter does not serve this model (y). Check the model id in config/models.toml."), "configuration", False),
    (RuntimeError("The Docker daemon is not running."), "sandbox", False),
    (KeyError("REQ-9"), "internal", False),
])
def test_failures_are_classified_with_a_recovery(error, category, retry):
    f = classify_failure(error, "generating code", "code")
    assert f["category"] == category and f["retry"] is retry
    assert f["title"] and f["recovery"] and "Something went wrong" not in f["title"]
    if category == "quota":
        assert f["resets_at"] == "2026-11-24T00:00:00Z" and "does not switch to another paid model" in f["recovery"]


# --- scenario 8: budget exhaustion stops safely and continues without paying twice ---------------------------------

async def test_budget_exhaustion_stops_keeps_work_and_the_retry_reuses_completed_calls(orch):
    project = await project_with_design(orch)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    design_version = project.meta().versions["design"]
    meta = project.meta()
    meta.budget = {"max_calls_per_operation": 2}           # code generation needs more than two calls
    project.save_meta(meta)

    await run(orch, project, lambda: orch.generate_code(project.id))
    meta = project.meta()
    assert meta.last_failure["category"] == "budget" and meta.last_failure["resumable"]
    assert meta.phases["code"].status == "failed" and not project.exists("code")     # nothing half-written
    assert meta.versions["design"] == design_version                                   # approved work kept
    error = [m for m in project.chat() if m["kind"] == "error"][-1]
    assert "budget" in error["text"].lower() and error["payload"]["failure"]["category"] == "budget"
    calls_before = meta.cost.calls

    meta.budget = {}
    project.save_meta(meta)
    await run(orch, project, lambda: orch.generate_code(project.id))
    op = [e for e in project.events() if e.get("type") == "operation" and e.get("label") == "generating code"][-1]
    assert op["status"] == "completed" and op["cached"] >= 2                           # the two paid answers re-used
    assert project.meta().cost.calls - calls_before == op["calls"]
    assert project.meta().last_failure is None and project.exists("code")


# --- scenario 9: a restart during a job ----------------------------------------------------------------------------

async def test_an_interrupted_job_is_reported_with_a_resumable_failure(orch):
    project = await project_with_design(orch)
    meta = project.meta()
    meta.job = {"label": "generating code", "phase": "code", "op": "x"}
    meta.phases["code"].status = "active"
    project.save_meta(meta)
    orch.recover_interrupted()                                  # what the server does when it starts
    meta = project.meta()
    assert meta.job is None and meta.phases["code"].status == "failed"
    assert meta.last_failure["category"] == "interrupted" and meta.last_failure["resumable"]
    assert not orch.is_busy(project.id)                         # no job is launched on its own


async def test_a_second_launch_while_busy_is_refused(orch):
    from wingman.orchestrator import BusyError
    project = await project_with_design(orch)
    orch.approve(project.id, "design")
    with pytest.raises(BusyError):
        orch.generate_code(project.id)                          # duplicate job
    await orch.join(project.id)
