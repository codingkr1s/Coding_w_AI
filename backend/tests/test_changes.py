"""Change Impact Studio, LLM budget and cache, on the mock LLM.

Mocked: every LLM answer (canned TaskFlow fixtures; the mock Developer returns no files for a revision, the mock
Tester restores files that differ from the reference). Real: versioned artefacts, trace-graph impact, guarded writer,
AST drift, pytest execution (local-unsandboxed runner enabled explicitly), snapshots and restore.
"""

from __future__ import annotations

import json

import pytest
from pydantic import BaseModel

from wingman.changes import ChangeError
from wingman.llm import BudgetLimits, CallScope, LLMCache, LLMRouter, OperationState, ProjectTotals
from wingman.llm.base import LLMResponse, Usage
from wingman.models.change import ALLOWED, ChangePlan
from wingman.models.code import CodeManifest, TestReport
from wingman.models.design import DesignModel
from wingman.models.requirements import RequirementsDoc
from wingman.models.review import Finding, ReviewReport
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools.docs import unrequested_changes
from wingman.tools.locate import relevant_requirements
from wingman.tools.plantuml import PlantUMLRenderer

from test_lifecycle import app_file, project_with_tests
from test_workflow import project_with_design, run


@pytest.fixture
def orch(settings, router):
    settings.allow_unsandboxed = True
    renderer = PlantUMLRenderer(settings.plantuml_url, public_fallback=False)
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router, renderer)


def plan_of(orch, project, change_id) -> ChangePlan:
    return orch.get_change(project, change_id)


# --- state machine ---------------------------------------------------------------------------------

def test_every_status_has_explicit_transitions():
    statuses = set(ChangePlan.model_fields["status"].annotation.__args__)
    assert statuses == set(ALLOWED)
    assert all(target in statuses for targets in ALLOWED.values() for target in targets)
    assert ALLOWED["restored"] == set()


# --- requirement change: analysis -> approval -> verification -> restore ------------------------------

async def test_requirement_change_is_analysed_without_touching_artefacts(orch):
    project = await project_with_tests(orch)
    before = project.meta().versions.copy()
    plan = orch.create_change(project.id, "requirement", "Tasks get a priority (low, medium, high).")
    await orch.join(project.id)
    plan = plan_of(orch, project, plan.id)

    assert plan.status == "awaiting_approval"
    assert plan.requirements_diff["added"] == ["REQ-11"]
    assert "class:Priority" in plan.design_diff["added"]
    relations = {i.id: i.relation for i in plan.impact}
    assert relations["REQ-11"] == "confirmed" and relations["class:Priority"] == "confirmed"
    assert "taskflow/models.py" in plan.affected_files           # Priority is an enum -> the models layer
    assert plan.tests_to_write == ["REQ-11"]
    assert plan.base_versions["requirements"] == before["requirements"]
    assert project.meta().versions == before                     # analysis writes no artefact
    assert any(s.actor == "tool:trace" for s in plan.steps) and any(s.actor == "architect" for s in plan.steps)
    assert plan.llm_calls == 2                                   # Analyst + Architect; review is rule-based


async def test_approved_requirement_change_is_applied_verified_and_restorable(orch):
    project = await project_with_tests(orch)
    old_reqs = project.read("requirements", RequirementsDoc)
    before = project.meta().versions.copy()
    plan = orch.create_change(project.id, "requirement", "Tasks get a priority (low, medium, high).")
    await orch.join(project.id)

    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    plan = plan_of(orch, project, plan.id)
    meta = project.meta()
    assert meta.versions["requirements"] == before["requirements"] + 1
    assert meta.phases["requirements"].status == "approved" and meta.phases["design"].status == "approved"
    assert "REQ-11" in {r.id for r in project.read("requirements", RequirementsDoc).requirements}
    assert any(a.startswith("requirements v") for a in plan.applied) and any(a.startswith("design v") for a in plan.applied)
    # The mock Developer proposes no file change, so the new enum is missing from the code: verification says so.
    assert plan.status == "verification_failed"
    assert plan.verification.tests_ran and plan.verification.structural_differences >= 1
    assert plan.verification.affected_requirements["REQ-11"] == "unverified"
    assert meta.phases["deploy"].status in ("locked", "stale")    # an old deployment never vouches for new code
    assert plan.snapshot.versions["requirements"] == before["requirements"]

    await run(orch, project, lambda: orch.restore_change(project.id, plan.id))
    plan = plan_of(orch, project, plan.id)
    assert plan.status == "restored"
    assert project.read("requirements", RequirementsDoc) == old_reqs
    assert "Priority" not in {c.name for c in project.read("design", DesignModel).classes}
    assert any(c["kind"] == "restore" for c in project._read_jsonl("changes.jsonl"))


async def test_a_repair_without_a_proposal_keeps_the_applied_state_honest(orch):
    project = await project_with_tests(orch)
    plan = orch.create_change(project.id, "requirement", "Tasks get a priority (low, medium, high).")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    assert plan_of(orch, project, plan.id).status == "verification_failed"
    await run(orch, project, lambda: orch.repair_change(project.id, plan.id))
    plan = plan_of(orch, project, plan.id)
    assert plan.status == "verification_failed" and plan.repair_rounds == 1     # not "failed": the change IS applied
    assert "no file change" in plan.error


async def test_a_plan_based_on_an_outdated_version_is_not_applied(orch):
    project = await project_with_tests(orch)
    plan = orch.create_change(project.id, "requirement", "Tasks get a priority (low, medium, high).")
    await orch.join(project.id)
    doc = project.read("requirements", RequirementsDoc)
    orch.edit_requirements(project.id, doc.model_copy(update={"summary": doc.summary + " Edited meanwhile."}))
    edited_version = project.meta().versions["requirements"]

    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    plan = plan_of(orch, project, plan.id)
    assert plan.status == "conflict" and "requirements" in plan.error
    assert project.meta().versions["requirements"] == edited_version     # nothing written
    assert not plan.applied


async def test_rejecting_a_plan_changes_nothing(orch):
    project = await project_with_tests(orch)
    plan = orch.create_change(project.id, "design", "Add a design decision about logging.")
    await orch.join(project.id)
    before = project.meta().versions.copy()
    rejected = orch.reject_change(project.id, plan.id)
    assert rejected.status == "rejected" and project.meta().versions == before
    with pytest.raises(ChangeError):
        orch.approve_change(project.id, plan.id)


# --- bug report: reproduce -> diagnose -> diff -> approve -> re-run -----------------------------------

async def test_bug_report_is_reproduced_diagnosed_fixed_and_verified(orch):
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    good = services.read_text()
    services.write_text(good.replace('if not title:\n            raise ValueError("The title must not be empty.")', "pass"))

    plan = orch.create_change(project.id, "bug", "Tasks with an empty title are accepted although they must be rejected.")
    await orch.join(project.id)
    plan = plan_of(orch, project, plan.id)
    assert plan.status == "awaiting_code_approval"
    assert [c.path for c in plan.code_changes] == ["taskflow/services.py"]
    assert "ValueError" in plan.code_changes[0].diff
    assert any(s.actor == "tool:pytest" and s.status == "warning" for s in plan.steps)   # reproduced by a failing test
    assert "pass" in services.read_text()                                                # nothing written yet

    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    plan = plan_of(orch, project, plan.id)
    assert services.read_text() == good
    assert plan.status == "completed"
    assert plan.verification.tests_ran and plan.verification.failed == 0 and plan.verification.passed > 0
    assert project.read("testrun", TestReport).ok


async def test_a_file_edited_after_the_diff_was_shown_is_not_overwritten(orch):
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    good = services.read_text()
    services.write_text(good.replace('if not title:\n            raise ValueError("The title must not be empty.")', "pass"))
    plan = orch.create_change(project.id, "bug", "Empty titles are accepted.")
    await orch.join(project.id)
    services.write_text(services.read_text() + "\n# edited after the review\n")

    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    plan = plan_of(orch, project, plan.id)
    assert plan.status == "conflict"
    assert services.read_text().endswith("# edited after the review\n")


# --- code-driven change: drift -> resolution ------------------------------------------------------------

async def test_hand_edit_becomes_a_code_change_that_updates_the_design(orch):
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text().replace(
        "class TaskService:", "class TaskService:\n    def count_open(self) -> int:\n        return 0\n", 1))
    plan = orch.create_change(project.id, "code", "Reconcile my hand edit.")
    await orch.join(project.id)
    plan = plan_of(orch, project, plan.id)
    assert plan.status == "awaiting_approval"
    assert "code_to_design" in plan.resolution_options
    assert any(f["kind"] == "extra_method" and "count_open" in f["element"] for f in plan.findings)
    assert plan.llm_calls == 0                                       # drift analysis is deterministic

    with pytest.raises(ChangeError):
        orch.approve_change(project.id, plan.id, None)               # a resolution must be chosen
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id, "code_to_design"))
    plan = plan_of(orch, project, plan.id)
    service = next(c for c in project.read("design", DesignModel).classes if c.name == "TaskService")
    assert "count_open" in {m.name for m in service.methods}
    assert plan.status in ("completed", "verification_failed") and plan.verification is not None


# --- chat after design approval opens a ChangePlan instead of editing ------------------------------------

async def test_chat_change_after_design_approval_becomes_a_change_plan(orch):
    project = await project_with_design(orch)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    design_version = project.meta().versions["design"]
    await run(orch, project, lambda: orch.developer_message(project.id, "Add a priority to tasks"))
    plans = orch.list_changes(project)
    assert len(plans) == 1 and plans[0].source == "chat" and plans[0].status == "awaiting_approval"
    assert project.meta().versions["design"] == design_version     # not applied


# --- design approval gate ----------------------------------------------------------------------------------

async def test_design_with_blocking_findings_needs_an_override(orch):
    project = await project_with_design(orch)
    report = project.read("review", ReviewReport)
    report.findings.append(Finding(id="R-99", severity="error", category="coverage", message="REQ-1 is not realized."))
    project.write("review", report, agent="reviewer", summary="test")

    await run(orch, project, lambda: orch.approve(project.id, "design"))
    assert project.meta().phases["design"].status == "review"
    assert "blocking" in project.chat()[-1]["text"]

    await run(orch, project, lambda: orch.approve(project.id, "design", "Accepted for the demo"))
    assert project.meta().phases["design"].status == "approved"
    assert any(c["kind"] == "override" for c in project._read_jsonl("changes.jsonl"))


# --- budget ------------------------------------------------------------------------------------------------

async def test_budget_stops_before_the_call_and_says_so(orch, settings):
    project = orch.store.create("Todo", "A simple to-do app for myself.")
    meta = project.meta()
    meta.budget = {"max_calls_per_project": 1}
    project.save_meta(meta)
    await run(orch, project, lambda: orch.start_project(project.id))      # 1 call: clarify
    await run(orch, project, lambda: orch.submit_answers(project.id, []))  # needs more: refused before calling
    assert project.meta().cost.calls == 1
    assert not project.exists("requirements")
    errors = [m for m in project.chat() if m["kind"] == "error"]
    assert errors and "budget" in errors[-1]["text"].lower()
    ops = [e for e in project.events() if e.get("type") == "operation" and e.get("status") == "budget"]
    assert ops


# --- cache -------------------------------------------------------------------------------------------------

class Answer(BaseModel):
    value: str


class CountingProvider:
    name = "count"

    def __init__(self):
        self.calls = 0

    async def status(self):
        return True, "ok"

    async def complete(self, model, request):
        self.calls += 1
        return LLMResponse(text=json.dumps({"value": f"answer {self.calls}"}), stop_reason="end_turn",
                           usage=Usage(input_tokens=10, output_tokens=5), model=f"count:{model}")


def scope(tmp_path, fresh=False, limits=BudgetLimits()):
    op = OperationState(op_id="t", label="t", fresh=fresh)
    return CallScope(limits=limits, operation=op, totals=lambda: ProjectTotals(0, 0, 0.0),
                     cache=LLMCache(tmp_path / "cache"), fresh=fresh)


async def test_identical_requests_reuse_the_cached_answer(settings, tmp_path):
    from wingman.config import AgentModelConfig
    settings.force_mock = False
    settings.default_agent = AgentModelConfig(chain=["count:m"])
    provider = CountingProvider()
    router = LLMRouter(settings, providers={"count": provider})
    ask = dict(agent="analyst", task="t", system="s", messages=[{"role": "user", "content": "same"}], schema=Answer)

    first = await router.complete(**ask, scope=scope(tmp_path))
    second = await router.complete(**ask, scope=scope(tmp_path))
    assert provider.calls == 1 and first.value == second.value

    changed = await router.complete(**{**ask, "messages": [{"role": "user", "content": "different"}]}, scope=scope(tmp_path))
    assert provider.calls == 2 and changed.value.value == "answer 2"            # new input -> new call

    fresh = await router.complete(**ask, scope=scope(tmp_path, fresh=True))
    assert provider.calls == 3 and fresh.value.value == "answer 3"              # explicit retry bypasses the cache

    assert LLMCache(tmp_path / "cache").clear() == 2
    await router.complete(**ask, scope=scope(tmp_path))
    assert provider.calls == 4                                                  # cleared -> called again


async def test_operation_limit_counts_every_request(settings, tmp_path):
    from wingman.config import AgentModelConfig
    from wingman.llm import BudgetExceededError
    settings.force_mock = False
    settings.default_agent = AgentModelConfig(chain=["count:m"])
    provider = CountingProvider()
    router = LLMRouter(settings, providers={"count": provider})
    s = scope(tmp_path, limits=BudgetLimits(max_calls_per_operation=1))
    s.cache = None
    await router.complete(agent="a", task="t", system="s", messages=[{"role": "user", "content": "x"}], scope=s)
    with pytest.raises(BudgetExceededError):
        await router.complete(agent="a", task="t", system="s", messages=[{"role": "user", "content": "y"}], scope=s)
    assert provider.calls == 1


# --- deterministic helpers ----------------------------------------------------------------------------------

def test_unrequested_changes_reports_modified_and_removed_elements(design):
    new = design.model_copy(deep=True)
    new.classes = [c for c in new.classes if c.name != "TaskController"]
    repo = next(c for c in new.classes if c.name == "TaskRepository")
    repo.description = "changed"
    task = next(c for c in new.classes if c.name == "Task")
    task.description = "changed too"
    result = unrequested_changes(design, new, "Add a due date field to the Task entity.")
    assert "class:TaskRepository" in result["changed"]               # "Task" does not license edits to TaskRepository
    assert "class:Task" not in result["changed"]                     # named by the request
    assert "class:TaskController" in unrequested_changes(design, new, "Add a due date field.")["removed"]
    assert unrequested_changes(design, new, "x", expected={"class:TaskRepository", "class:Task"})["changed"] == []


def test_bug_text_is_matched_to_requirements(requirements):
    hits = relevant_requirements(requirements, "Deleting a task does not remove it")
    assert hits and hits[0][1] > 0
    assert relevant_requirements(requirements, "see REQ-3")[0] == ("REQ-3", 1.0)
    assert relevant_requirements(requirements, "") == []
