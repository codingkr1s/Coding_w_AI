"""End-to-end orchestration on the mock provider: P1 -> P2/P3 -> change propagation."""

import pytest

from wingman.llm.mock_provider import FIXTURES
from wingman.models.design import DesignModel
from wingman.models.requirements import Clarifications, RequirementsDoc, RequirementsRevision
from wingman.models.review import ReviewReport
from wingman.orchestrator import BusyError, Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools.plantuml import PlantUMLRenderer


@pytest.fixture
def orch(settings, router):
    renderer = PlantUMLRenderer(settings.plantuml_url, public_fallback=False)
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router, renderer)


async def run(orch, project, start):
    start()
    await orch.join(project.id)


async def project_with_design(orch):
    project = orch.store.create("Todo", "A simple to-do app for myself.")
    await run(orch, project, lambda: orch.start_project(project.id))
    await run(orch, project, lambda: orch.submit_answers(project.id, []))
    await run(orch, project, lambda: orch.approve(project.id, "requirements"))
    return project


async def test_clarify_answer_draft(orch):
    project = orch.store.create("Todo", "A simple to-do app for myself.")
    await run(orch, project, lambda: orch.start_project(project.id))

    assert project.meta().phases["requirements"].status == "active"
    assert orch.pending_questions(project)
    questions_msg = project.chat()[-1]
    assert questions_msg["kind"] == "questions" and questions_msg["agent"] == "analyst"
    first = questions_msg["payload"]["questions"][0]["id"]

    await run(orch, project, lambda: orch.submit_answers(project.id, [{"question_id": first, "answer": "Web app"}]))

    clar = project.read("clarifications", Clarifications)
    assert clar.rounds[0].answers[0].answer == "Web app"
    assert clar.rounds[0].answers[1].used_default  # unanswered questions take the default
    assert project.exists("requirements")
    assert project.meta().phases["requirements"].status == "review"
    assert (project.dir / "docs" / "requirements.md").read_text().startswith("# Requirements: Todo")


async def test_approval_creates_reviewed_design(orch):
    project = await project_with_design(orch)
    meta = project.meta()
    assert meta.phases["requirements"].status == "approved"
    assert meta.phases["design"].status == "review"
    assert meta.phases["refinement"].status == "active"
    assert meta.basis["design"] == meta.versions["requirements"]
    assert project.exists("review")
    diagrams = {p.name for p in (project.dir / "design" / "diagrams").glob("*.puml")}
    assert {"use-cases.puml", "classes.puml", "components.puml", "deployment.puml", "seq-1.puml"} <= diagrams
    assert any(m["kind"] == "review" for m in project.chat())


async def test_requirement_edit_marks_design_stale_and_propagates(orch):
    project = await project_with_design(orch)
    revised = RequirementsRevision.model_validate_json((FIXTURES / "analyst.revise.json").read_text()).document

    orch.edit_requirements(project.id, revised)
    meta = project.meta()
    assert meta.phases["requirements"].status == "review"
    assert meta.phases["design"].status == "stale"

    await run(orch, project, lambda: orch.approve(project.id, "requirements"))
    design = project.read("design", DesignModel)
    assert any(c.name == "Priority" for c in design.classes)
    assert project.meta().phases["design"].status == "review"
    assert any(h["summary"].startswith("Propagated") for h in project.history())
    review = project.read("review", ReviewReport)
    assert not any("REQ-11" in f.message and f.severity == "error" for f in review.findings)


async def test_design_change_without_requirement_is_flagged_not_auto_fixed(orch):
    project = await project_with_design(orch)
    version = project.meta().versions["design"]
    await run(orch, project, lambda: orch.developer_message(project.id, "Add a priority to tasks"))
    # A chat change before the design approval is a proposal: nothing is written until it is accepted.
    assert project.meta().versions["design"] == version
    assert project.chat()[-1]["kind"] == "design_proposal"
    await run(orch, project, lambda: orch.resolve_design_proposal(project.id, "D1", True))
    assert project.meta().versions["design"] == version + 1
    # The mock architect adds Priority for REQ-11, which the requirements do not contain yet.
    review = project.read("review", ReviewReport)
    assert any("REQ-11" in f.message and f.severity == "error" for f in review.findings)
    assert project.meta().phases["design"].status == "review"


async def test_questions_and_chat_approval(orch):
    project = await project_with_design(orch)
    await run(orch, project, lambda: orch.developer_message(project.id, "Why is there a TaskService?"))
    assert project.chat()[-1]["agent"] == "architect"

    await run(orch, project, lambda: orch.developer_message(project.id, "Looks good, approve"))
    meta = project.meta()
    # A chat message never approves: it names the control that does.
    assert meta.phases["design"].status == "review"
    assert "Approve design" in project.chat()[-1]["text"] and project.chat()[-1]["payload"]["action"]["view"] == "design"
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    assert project.meta().phases["refinement"].status == "approved"


async def test_note_during_clarification_is_kept(orch):
    project = orch.store.create("Todo", "A simple to-do app for myself.")
    await run(orch, project, lambda: orch.start_project(project.id))
    await run(orch, project, lambda: orch.developer_message(project.id, "It must work offline."))
    assert "It must work offline." in project.meta().description


async def test_busy_project_rejects_new_work(orch):
    project = orch.store.create("Todo", "A simple to-do app for myself.")
    orch.start_project(project.id)
    with pytest.raises(BusyError):
        orch.developer_message(project.id, "hello")
    await orch.join(project.id)


async def test_requirement_ids_are_never_reused(orch):
    project = await project_with_design(orch)
    doc = project.read("requirements", RequirementsDoc)
    doc.requirements = [r for r in doc.requirements if r.id != "REQ-10"]
    orch.edit_requirements(project.id, doc)
    assert orch.next_requirement_number(project) == 11
