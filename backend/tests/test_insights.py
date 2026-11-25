"""Living Blueprint statuses, version comparison and Evidence Lab: derived from persisted state only (mock LLM)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from wingman.api import create_app
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools.plantuml import PlantUMLRenderer

from test_lifecycle import app_file, project_with_tests
from test_workflow import project_with_design


@pytest.fixture
def orch(settings, router):
    settings.allow_unsandboxed = True
    renderer = PlantUMLRenderer(settings.plantuml_url, public_fallback=False)
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router, renderer)


def by_id(blueprint):
    return {n["id"]: n for n in blueprint["nodes"]}


async def test_blueprint_statuses_reflect_tests_drift_and_hand_edits(orch):
    project = await project_with_tests(orch)
    nodes = by_id(orch.blueprint_of(project))
    assert nodes["REQ-2"]["status"] == "verified"
    assert any(n["type"] == "test" and n["status"] == "verified" for n in nodes.values())
    assert nodes["class:Task"]["status"] == "approved"           # approved design, no drift: approved, not "verified"
    assert {n["layer"] for n in nodes.values()} >= {0, 1, 2, 3, 4}

    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text().replace("def complete_task", "def finish_task", 1))
    orch._scan_drift(project, quiet=True)
    nodes = by_id(orch.blueprint_of(project))
    assert nodes["class:TaskService"]["status"] == "missing"     # a designed method disappeared from the code
    assert nodes["file:taskflow/services.py"]["status"] == "modified"
    assert any("complete_task" in r for r in nodes["class:TaskService"]["reasons"])


async def test_requirement_modified_after_approval_is_marked(orch):
    project = await project_with_design(orch)
    doc = project.read("requirements", __import__("wingman.models.requirements", fromlist=["RequirementsDoc"]).RequirementsDoc)
    first = doc.requirements[0]
    changed = doc.model_copy(update={"requirements": [first.model_copy(update={"title": first.title + " (edited)"}), *doc.requirements[1:]]})
    orch.edit_requirements(project.id, changed)
    nodes = by_id(orch.blueprint_of(project))
    assert nodes[first.id]["status"] == "modified"


async def test_version_comparison_lists_elements_and_relationships(orch):
    project = await project_with_design(orch)
    await orch.join(project.id)
    orch.developer_message(project.id, "Add a priority to tasks")   # mock Architect revision: adds Priority
    await orch.join(project.id)
    orch.resolve_design_proposal(project.id, "D1", True)           # a chat design change is applied only when accepted
    await orch.join(project.id)
    v = project.meta().versions["design"]
    result = orch.compare_versions(project, "design", 1, v)
    assert "class:Priority" in result["diff"]["added"]
    assert result["details"]["class:Priority"]["before"] is None
    with pytest.raises(KeyError):
        orch.compare_versions(project, "design", 1, 99)


async def test_evidence_separates_mock_from_real_and_reports_only_measurements(orch):
    project = await project_with_tests(orch)
    evidence = orch.evidence_of(project)
    assert evidence["llm"]["mode"] == "mock"
    assert evidence["llm"]["usd"] == 0 and evidence["llm"]["calls"] > 0
    assert evidence["mutation"] is None                           # not measured -> null, never a made-up number
    assert evidence["tests"]["ok"] and evidence["requirements"]["verified"] >= 1


def test_new_endpoints_answer_over_http(settings, router):
    client = TestClient(create_app(settings, router))
    pid = client.post("/api/projects", json={"name": "Todo", "description": "A simple to-do app for myself."}).json()["id"]
    for path in ("blueprint", "evidence", "verification", "budget", "changes"):
        response = client.get(f"/api/projects/{pid}/{path}")
        assert response.status_code == 200, path
    budget = client.put(f"/api/projects/{pid}/budget", json={"max_calls_per_project": 50}).json()
    assert budget["limits"]["max_calls_per_project"] == 50 and budget["overrides"] == {"max_calls_per_project": 50}
    assert client.get(f"/api/projects/{pid}/changes/CH-9").status_code == 404
    assert client.get(f"/api/projects/{pid}/compare?artefact=code&a=1&b=2").status_code == 400
