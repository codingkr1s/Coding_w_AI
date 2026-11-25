"""AI design re-review (Architecture -> Review & refine -> "Re-run AI review"): the current design version is
reviewed, earlier AI findings are reconciled (never "fixed" just because they were not repeated), repeated reviews do
not duplicate findings, and the design, its approval and the code are never changed. Mock LLM with scripted reviews."""

from __future__ import annotations

import pytest

from wingman.agents import base
from wingman.models.design import DesignModel, DeploymentNode
from wingman.models.review import LLMFinding, LLMReview, PreviousVerdict, ReviewReport

from test_lifecycle import orch, project_with_code  # noqa: F401
from test_workflow import project_with_design, run

DOCKER = LLMFinding(severity="warning", category="consistency", elements=["DockerContainer", "REQ-16"],
                    message="Deployment as a single Docker container contradicts REQ-16.",
                    suggestion="Run it as a local process.")
NAMING = LLMFinding(severity="warning", category="naming", elements=["TaskService"],
                    message="TaskService mixes listing and persistence concerns.", suggestion="Split it.")
NEW = LLMFinding(severity="info", category="quality", elements=["TaskController"],
                 message="TaskController validates input that the service validates again.", suggestion="Validate once.")


@pytest.fixture
def scripted(monkeypatch):
    """The reviewer returns the next scripted LLMReview; every reviewer call is recorded."""
    script: list[LLMReview] = []
    calls: list[str] = []
    original = base.Agent.ask

    async def ask(self, task, system, content, schema=None, max_tokens=16000):
        if task == "reviewer.review" and script:
            calls.append(content)
            return script.pop(0)
        return await original(self, task, system, content, schema, max_tokens)

    monkeypatch.setattr(base.Agent, "ask", ask)
    return script, calls


async def with_docker(orch, scripted, approved=False):
    script, _ = scripted
    project = await project_with_design(orch)
    review = project.read("review", ReviewReport)          # start without the fixture's own AI findings
    project.write("review", review.model_copy(update={"findings": [f for f in review.findings if f.source != "llm"]}),
                  agent="reviewer", summary="rules only")
    design = project.read("design", DesignModel)
    design.deployment.append(DeploymentNode.model_validate({**design.deployment[0].model_dump(), "name": "DockerContainer"}))
    project.write("design", design, agent="architect", summary="docker")
    script.append(LLMReview(findings=[DOCKER, NAMING], summary="two findings"))
    await run(orch, project, lambda: orch.rereview_design(project.id))
    if approved:
        await run(orch, project, lambda: orch.approve(project.id, "design", "test fixture"))
    return project


def remove_docker(project):
    design = project.read("design", DesignModel)
    design.deployment = [n for n in design.deployment if n.name != "DockerContainer"]
    project.write("design", design, agent="architect", summary="removed docker")


def ai(project) -> list:
    return [f for f in project.read("review", ReviewReport).findings if f.source == "llm"]


async def test_the_review_records_the_design_version_it_examined(orch, scripted):
    project = await with_docker(orch, scripted)
    review = project.read("review", ReviewReport)
    assert review.ai_design_version == project.meta().versions["design"] and review.ai_reviewed_at
    remove_docker(project)
    assert project.read("review", ReviewReport).ai_design_version < project.meta().versions["design"]   # stale now


async def test_a_removed_element_supersedes_its_finding_and_a_repeated_one_keeps_its_id(orch, scripted):
    script, calls = scripted
    project = await with_docker(orch, scripted)
    ids = {f.message: f.id for f in ai(project)}
    remove_docker(project)
    script.append(LLMReview(findings=[NAMING, NEW], summary="re-review"))
    await run(orch, project, lambda: orch.rereview_design(project.id))
    review = project.read("review", ReviewReport)
    current = {f.message: f for f in ai(project)}
    assert review.ai_design_version == project.meta().versions["design"]
    assert current[NAMING.message].id == ids[NAMING.message] and current[NAMING.message].reconciliation == "still_open"
    assert current[NEW.message].reconciliation == "new"
    assert [f.reconciliation for f in review.closed] == ["superseded"] and "DockerContainer" in review.closed[0].status_note
    assert review.reconciled == {"still_open": 1, "new": 1, "uncertain": 0, "resolved": 0, "superseded": 1}
    assert "Earlier AI findings to re-check" in calls[-1] and ids[DOCKER.message] in calls[-1]


async def test_an_omitted_finding_is_uncertain_not_fixed(orch, scripted):
    script, _ = scripted
    project = await with_docker(orch, scripted)
    script.append(LLMReview(findings=[DOCKER], summary="only docker"))      # NAMING omitted, TaskService still exists
    await run(orch, project, lambda: orch.rereview_design(project.id))
    naming = next(f for f in ai(project) if f.message == NAMING.message)
    assert naming.reconciliation == "uncertain" and naming.status == "uncertain" and "not confirmed resolved" in naming.status_note


async def test_an_explicit_resolved_verdict_closes_it_labelled_as_ai_judgement(orch, scripted):
    script, _ = scripted
    project = await with_docker(orch, scripted)
    naming_id = next(f.id for f in ai(project) if f.message == NAMING.message)
    script.append(LLMReview(findings=[DOCKER], summary="x", previous=[
        PreviousVerdict(id=naming_id, verdict="resolved", evidence="TaskRepository now owns persistence")]))
    await run(orch, project, lambda: orch.rereview_design(project.id))
    closed = project.read("review", ReviewReport).closed[0]
    assert closed.reconciliation == "resolved" and "AI judgement" in closed.status_note and "TaskRepository" in closed.status_note


async def test_re_reviewing_the_same_version_does_not_duplicate_findings(orch, scripted):
    script, _ = scripted
    project = await with_docker(orch, scripted)
    for _ in range(2):
        script.append(LLMReview(findings=[DOCKER, NAMING], summary="same"))
        await run(orch, project, lambda: orch.rereview_design(project.id))
    assert sorted(f.message for f in ai(project)) == sorted([DOCKER.message, NAMING.message])


async def test_a_re_review_of_an_approved_design_changes_nothing_but_the_review(orch, scripted):
    script, _ = scripted
    project = await with_docker(orch, scripted, approved=True)
    meta = project.meta()
    before = (dict(meta.versions), {k: v.status for k, v in meta.phases.items()}, dict(meta.approved_versions))
    script.append(LLMReview(findings=[DOCKER, NAMING, NEW], summary="more"))
    await run(orch, project, lambda: orch.rereview_design(project.id))
    meta = project.meta()
    versions = dict(meta.versions)
    assert versions.pop("review") == before[0]["review"] + 1
    assert versions == {k: v for k, v in before[0].items() if k != "review"}
    assert {k: v.status for k, v in meta.phases.items()} == before[1] and dict(meta.approved_versions) == before[2]
    assert orch.list_changes(project) == []


async def test_a_design_change_during_the_review_keeps_it_as_a_review_of_the_older_version(orch, scripted, monkeypatch):
    script, _ = scripted
    project = await with_docker(orch, scripted)
    reviewed = project.meta().versions["design"]
    original = base.Agent.ask

    async def ask(self, task, system, content, schema=None, max_tokens=16000):
        if task == "reviewer.review":
            remove_docker(project)                                      # v+1 appears while the review runs
            return LLMReview(findings=[DOCKER], summary="late")
        return await original(self, task, system, content, schema, max_tokens)

    monkeypatch.setattr(base.Agent, "ask", ask)
    await run(orch, project, lambda: orch.rereview_design(project.id))
    review = project.read("review", ReviewReport)
    assert review.ai_design_version == reviewed < project.meta().versions["design"]
    assert "the design is now" in next(f for f in ai(project)).status_note


async def test_a_failed_review_keeps_the_previous_one(orch, scripted, monkeypatch):
    project = await with_docker(orch, scripted)
    version = project.meta().versions["review"]
    original = base.Agent.ask

    async def ask(self, task, system, content, schema=None, max_tokens=16000):
        if task == "reviewer.review":
            raise RuntimeError("provider down")
        return await original(self, task, system, content, schema, max_tokens)

    monkeypatch.setattr(base.Agent, "ask", ask)
    await run(orch, project, lambda: orch.rereview_design(project.id))
    assert project.meta().versions["review"] == version and len(ai(project)) == 2


async def test_the_budget_stops_a_re_review_before_any_call(orch, scripted):
    script, calls = scripted
    project = await with_docker(orch, scripted)
    meta = project.meta()
    meta.budget = {"max_calls_per_project": meta.cost.calls}
    project.save_meta(meta)
    version = project.meta().versions["review"]
    await run(orch, project, lambda: orch.rereview_design(project.id))   # through the router: the budget applies
    assert project.meta().versions["review"] == version and len(ai(project)) == 2
    assert "budget" in str(project.meta().last_failure or "").lower() or \
        any("budget" in m["text"].lower() for m in project.chat()[-2:])


async def test_without_a_design_there_is_nothing_to_re_review(orch):
    project = orch.store.create("Empty", "A simple to-do app for myself.")
    with pytest.raises(ValueError):
        orch.rereview_design(project.id)
