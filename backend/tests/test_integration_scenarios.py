"""Cross-feature scenarios 4, 5 and 10 on the mock project (no paid model call).

Real: change plans, design versioning, AST drift, reconciliation, guarded writes, verification read models (Blueprint,
Verification). Mocked: model answers (canned TaskFlow fixtures).
"""

from __future__ import annotations

import pytest

from wingman.models.design import DesignModel
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools.plantuml import PlantUMLRenderer

from test_lifecycle import app_file, project_with_tests
from test_workflow import project_with_design, run


@pytest.fixture
def orch(settings, router):
    settings.allow_unsandboxed = True
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router,
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))


# --- scenario 4: a design change keeps unrelated design and is reviewed before anything is written ---------------

async def test_a_design_change_is_a_reviewed_plan_that_preserves_unrelated_design(orch):
    project = await project_with_design(orch)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    before = project.read("design", DesignModel)
    version = project.meta().versions["design"]
    plan = orch.create_change(project.id, "design", "Make the persistence a replaceable repository interface.")
    await orch.join(project.id)
    plan = orch.get_change(project, plan.id)
    assert plan.status == "awaiting_approval" and project.meta().versions["design"] == version   # nothing written yet
    touched = {r.split(":", 1)[-1] for k in ("added", "changed", "removed") for r in plan.design_diff.get(k, [])}
    untouched = [c for c in before.classes if c.name not in touched]
    proposed = {c.name: c for c in plan.proposed_design.classes}
    assert untouched and all(proposed.get(c.name) == c for c in untouched)             # unrelated classes identical
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    assert project.meta().versions["design"] == version + 1
    assert project.exists("design")


# --- scenario 5: a changed method signature is detected and reconciled without overwriting the code --------------

async def test_a_changed_signature_is_drift_that_the_developer_resolves(orch):
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    edited = services.read_text().replace("def complete_task(self, task_id: int) -> Task:",
                                          "def complete_task(self, task_id: int, note: str = \"\") -> Task:")
    services.write_text(edited)
    plan = orch.create_change(project.id, "auto", "Reconcile my hand edits with the design")
    await orch.join(project.id)
    plan = orch.get_change(project, plan.id)
    assert plan.kind == "code" and plan.status == "awaiting_approval"
    assert any(f.get("kind") == "signature_changed" and "complete_task" in f.get("element", "") for f in plan.findings)
    assert plan.resolution_options == ["code_to_design", "design_to_code", "defer"]
    assert services.read_text() == edited                                               # never overwritten silently

    await run(orch, project, lambda: orch.approve_change(project.id, plan.id, "code_to_design"))
    service = next(c for c in project.read("design", DesignModel).classes if c.name == "TaskService")
    method = next(m for m in service.methods if m.name == "complete_task")
    assert [p.name for p in method.parameters][-1] == "note"
    assert services.read_text() == edited


# --- scenario 10: after an applied change every view reports the same versions ----------------------------------

async def test_after_an_applied_edit_all_views_agree_on_versions_and_evidence(orch):
    project = await project_with_tests(orch)
    plan = orch.create_change(project.id, "auto", "Add a comment at the top of main.py saying 'entry point'")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    plan = orch.get_change(project, plan.id)
    code_version = project.meta().versions["code"]
    # A comment-only edit reuses the run (identical syntax tree): every view names the run's version and calls it valid.
    run_version = plan.verification.code_version
    assert plan.status == "completed" and plan.verification.evidence == "reused" and run_version < code_version

    verification = orch.verification_of(project)
    assert verification["tests"]["currency"]["state"] == "equivalent"
    rows = verification["requirements"]
    assert rows and all(r["run_code_version"] == run_version for r in rows)             # the run the evidence comes from
    assert {r["status"] for r in rows} <= {"verified", "unverified", "n/a"}
    blueprint = orch.blueprint_of(project)
    assert blueprint["versions"]["code"] == code_version
    tests = [n for n in blueprint["nodes"] if n["type"] == "test"]
    assert tests and all(n["status"] == "verified" for n in tests)                      # no stale or failing claim
    analysis = orch.test_analysis(project)
    assert not analysis.stale and analysis.summary["affected"] == 0
