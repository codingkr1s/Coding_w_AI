"""Change Studio precision: what a change modifies vs what it may affect, edit categories, approval gates, honest
verification wording, focused impact, and human-readable version comparison.

Regression cases come from the real Sports Booking Manager run (CH-1 comment edit, CH-2 24-hour cancellation rule).
Mocked: model answers (canned TaskFlow fixtures; the Developer revision is replaced where a code diff is needed).
Real: versioned artefacts, trace graph, guarded writer, AST comparison, pytest execution, snapshots and restore.
"""

from __future__ import annotations

import pytest

from wingman.agents.developer import Developer
from wingman.models.code import GeneratedFile, ModuleOutput
from wingman.models.design import DesignModel
from wingman.models.requirements import RequirementsDoc
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools.change_scope import categorize, is_trivial
from wingman.tools.codetrace import impact
from wingman.tools.design_changes import design_changes, requirement_changes
from wingman.llm.mock_provider import FIXTURES
from wingman.tools.plantuml import PlantUMLRenderer

from test_lifecycle import app_file, project_with_tests
from test_workflow import run

REQUEST = "Tasks get a priority (low, medium, high)."


@pytest.fixture
def orch(settings, router):
    settings.allow_unsandboxed = True
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router,
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))


# --- H4: edit categories (deterministic, AST) -----------------------------------------------------------------

BEFORE = '''"""Services. [wingman: class:BookingService REQ-13]"""


class BookingService:
    def cancel(self, booking_id: int) -> None:
        """Cancel. [wingman: REQ-13]"""
        return None
'''


def test_a_comment_is_a_comment_and_an_annotation_is_metadata_not_behaviour():
    assert categorize("svc.py", BEFORE, "# Sports Booking Manager\n" + BEFORE)["category"] == "comments"
    tagged = categorize("svc.py", BEFORE, BEFORE.replace("[wingman: REQ-13]", "[wingman: REQ-13 REQ-25]"))
    assert tagged["category"] == "metadata" and "REQ-25" in tagged["summary"]
    rule = BEFORE.replace("        return None", "        if booking_id < 0:\n            raise ValueError('x')\n        return None")
    behaviour = categorize("svc.py", BEFORE, rule)
    assert behaviour["category"] == "behaviour" and "BookingService.cancel" in behaviour["summary"]
    new_method = BEFORE + "\n    def window(self, start) -> None:\n        return None\n"
    assert categorize("svc.py", BEFORE, new_method)["category"] == "structure"
    assert categorize("tests/test_x.py", None, "def test_a(): pass\n")["category"] == "tests"
    assert categorize("requirements.txt", "a\n", "a\nb\n")["category"] == "config"
    assert is_trivial([{"category": "comments"}, {"category": "metadata"}]) and not is_trivial([{"category": "behaviour"}])


# --- F1/H2: hubs are reached, never crossed; deployment files are never direct targets ---------------------------

def test_impact_does_not_cross_components_actors_or_deployment_files():
    trace = {"nodes": [{"id": i, "type": t, "label": i, "detail": d} for i, t, d in [
        ("REQ-1", "requirement", ""), ("class:Customer", "class", ""), ("class:Booking", "class", ""),
        ("component:Domain", "component", ""), ("actor:Staff", "actor", ""), ("UC-1", "use-case", ""), ("UC-4", "use-case", ""),
        ("file:Dockerfile", "file", "deployment artefact"), ("file:models.py", "file", ""), ("code:Customer", "code", ""),
        ("code:Booking", "code", "")]],
        "edges": [{"source": s, "target": t, "kind": k, "detail": ""} for s, t, k in [
            ("class:Customer", "REQ-1", "supports"), ("component:Domain", "class:Customer", "contains"),
            ("component:Domain", "class:Booking", "contains"), ("file:Dockerfile", "component:Domain", "deploys"),
            ("UC-1", "REQ-1", "realizes"), ("actor:Staff", "UC-1", "participates in"), ("actor:Staff", "UC-4", "participates in"),
            ("file:models.py", "code:Customer", "contains"), ("file:models.py", "code:Booking", "contains"),
            ("code:Customer", "class:Customer", "implements"), ("code:Booking", "class:Booking", "implements")]]}
    reached = {i["id"] for group in impact(trace, ["REQ-1"])["affected"].values() for i in group}
    assert {"class:Customer", "UC-1", "component:Domain", "actor:Staff", "code:Customer", "file:models.py"} <= reached
    assert not reached & {"class:Booking", "UC-4", "file:Dockerfile", "code:Booking"}   # only through hubs
    assert "component:Domain" in {i["id"] for g in impact(trace, ["file:Dockerfile"])["affected"].values() for i in g}


async def test_a_requirement_change_never_targets_deployment_files(orch):
    project = await project_with_tests(orch)
    from wingman.models.code import CodeManifest
    manifest_files = [f.path for f in project.read("code", CodeManifest).files]
    files = {"Dockerfile": "FROM python:3.12-slim\n", ".dockerignore": "tests/\n"}
    infos = {p: {"kind": "deploy", "layer": "deploy", "elements": [], "requirement_ids": []} for p in files}
    manifest, _ = orch._store_files(project, files, infos, overwrite=False, origin="devops",
                                    manifest=project.read("code", CodeManifest))
    orch._save_manifest(project, manifest, "devops", "deploy files")
    assert "Dockerfile" not in manifest_files
    plan = orch.create_change(project.id, "requirement", REQUEST)
    await orch.join(project.id)
    plan = orch.get_change(project, plan.id)
    assert not {"Dockerfile", ".dockerignore"} & set(plan.affected_files)
    extras = orch.change_extras(project, plan)
    assert not {"file:Dockerfile", "file:.dockerignore"} & set(extras["scope"]["direct"] + extras["scope"]["indirect"])
    assert extras["scope"]["review"] and "REQ-11" in extras["scope"]["review"]


# --- H3: the approval contract at the code gate --------------------------------------------------------------------

def _developer_writes_priority(monkeypatch, project):
    path = "taskflow/models.py"
    original = app_file(project, path).read_text()

    async def revise(self, design, requirements, files, instruction, classes, toolbox=None):
        return ModuleOutput(files=[GeneratedFile(path=path, content=original + "\n\nclass Priority:\n    LOW = 'low'\n",
                                                 elements=["class:Priority"])], deviations=[])
    monkeypatch.setattr(Developer, "revise", revise)
    return path, original


async def test_rejecting_the_code_diff_restores_what_the_plan_gate_wrote(orch, monkeypatch):
    project = await project_with_tests(orch)
    path, original = _developer_writes_priority(monkeypatch, project)
    old_reqs = project.read("requirements", RequirementsDoc)
    old_classes = {c.name for c in project.read("design", DesignModel).classes}
    plan = orch.create_change(project.id, "requirement", REQUEST)
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    plan = orch.get_change(project, plan.id)
    assert plan.status == "awaiting_code_approval" and plan.applied              # gate 1 wrote requirements + design
    gates = {g["id"]: g for g in orch.change_extras(project, plan)["gates"]}
    assert gates["plan"]["state"] == "approved" and gates["code"]["state"] == "pending"
    assert "requirements v" in gates["authoritative"]["writes"]
    assert plan.code_changes[0].category in ("structure", "behaviour")

    orch.reject_change(project.id, plan.id)
    await orch.join(project.id)
    plan = orch.get_change(project, plan.id)
    assert plan.status == "restored"                                            # no mixed state left behind
    assert project.read("requirements", RequirementsDoc).requirements == old_reqs.requirements
    assert {c.name for c in project.read("design", DesignModel).classes} == old_classes
    assert app_file(project, path).read_text() == original                     # the code was never written
    assert project.meta().phases["code"].status != "stale"


async def test_keeping_requirements_and_design_after_rejecting_the_code_is_explicit(orch, monkeypatch):
    project = await project_with_tests(orch)
    _developer_writes_priority(monkeypatch, project)
    plan = orch.create_change(project.id, "requirement", REQUEST)
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    orch.reject_change(project.id, orch.get_change(project, plan.id).id, keep_applied=True)
    plan = orch.get_change(project, plan.id)
    assert plan.status == "rejected" and "Kept" in plan.steps[-1].detail
    assert project.meta().phases["code"].status == "stale"                       # code does not implement the design
    assert "Priority" in {c.name for c in project.read("design", DesignModel).classes}
    await run(orch, project, lambda: orch.restore_change(project.id, plan.id))      # still restorable afterwards
    assert orch.get_change(project, plan.id).status == "restored"


# --- H6/B9/scenario 7: a comment-only edit -------------------------------------------------------------------------

async def test_a_comment_edit_reuses_valid_evidence_and_has_no_architectural_impact(orch):
    project = await project_with_tests(orch)
    plan = orch.create_change(project.id, "auto", "Add a comment at the top of taskflow/models.py saying 'Domain models'")
    await orch.join(project.id)
    plan = orch.get_change(project, plan.id)
    assert plan.kind == "edit" and plan.impact == [] and plan.code_changes[0].category == "comments"
    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    plan = orch.get_change(project, plan.id)
    v = plan.verification
    assert plan.status == "completed" and not v.tests_ran and v.evidence == "reused"   # no fabricated test run
    assert "not re-run" in v.evidence_note and v.passed > 0
    extras = orch.change_extras(project, plan)
    assert extras["trivial"] and not extras["show_blueprint"]
    assert extras["outcome"]["state"] == "reused_evidence"
    assert extras["scope"]["modified"] == ["taskflow/models.py"]


async def test_a_comment_edit_after_a_behaviour_change_runs_the_tests(orch):
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    orch.save_code_file(project.id, "taskflow/services.py", services.read_text() + "\n\nLIMIT = 3\n")
    plan = orch.create_change(project.id, "auto", "Add a comment at the top of taskflow/models.py saying 'Domain models'")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    v = orch.get_change(project, plan.id).verification
    assert v.tests_ran and v.evidence == "executed"                              # the old run no longer applies


# --- H5: rules with a numeric limit get boundary-focused tests -------------------------------------------------------

def test_a_limit_rule_yields_boundary_hints_and_other_requirements_do_not():
    from wingman.models.requirements import Requirement
    from wingman.tools.change_scope import boundary_hints
    req25 = Requirement(id="REQ-25", title="Reject late cancellation", type="functional", priority="must", source=["dev"],
                        statement="The system shall reject cancellation of an active booking whose start time is less "
                                  "than 24 hours after the current local date and time.", acceptance_criteria=[])
    plain = Requirement(id="REQ-1", title="Register a customer", type="functional", priority="must", source=["dev"],
                        statement="The system shall register a customer with a name and phone.", acceptance_criteria=[])
    hints = boundary_hints([req25, plain])
    assert len(hints) == 1 and hints[0].startswith("REQ-25") and "exactly at 24 hours" in hints[0]
    assert "unchanged" in hints[0]


# --- G: human-readable comparison ---------------------------------------------------------------------------------

def test_design_comparison_is_summarised_from_the_structured_model():
    design = DesignModel.model_validate_json((FIXTURES / "architect.design.json").read_text(encoding="utf-8"))
    new = design.model_copy(deep=True)
    cls = new.classes[0]
    cls.methods = cls.methods[1:]
    new.sequences[0].steps = new.sequences[0].steps[:-1]
    changes = design_changes(design, new)
    by_ref = {c["ref"]: c for c in changes}
    assert any(line.startswith("method removed:") for line in by_ref[f"class:{cls.name}"]["changes"])
    seq = by_ref[new.sequences[0].id]
    assert any(line.startswith("step ") and "removed" in line for line in seq["changes"])
    assert all("{" not in line for c in changes for line in c["changes"])            # no serialized JSON


def test_requirement_comparison_lists_criteria_changes():
    doc = RequirementsDoc.model_validate_json((FIXTURES / "analyst.draft.json").read_text(encoding="utf-8"))
    new = doc.model_copy(deep=True)
    new.requirements[0].acceptance_criteria = new.requirements[0].acceptance_criteria + ["Given x, when y, then z."]
    changes = requirement_changes(doc, new)
    assert changes[0]["change"] == "changed" and any("criterion" in line and "added" in line for line in changes[0]["changes"])
