import httpx
import pytest

from wingman.api import create_app


@pytest.fixture
async def client(settings, router):
    app = create_app(settings, router)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        client.app = app
        yield client


async def wait(client, project_id):
    await client.app.state.orchestrator.join(project_id)


async def test_project_lifecycle_over_http(client):
    response = await client.post("/api/projects", json={"name": "My Todo", "description": "A to-do app for one person."})
    assert response.status_code == 201
    project_id = response.json()["id"]
    assert project_id == "my-todo"
    await wait(client, project_id)

    state = (await client.get(f"/api/projects/{project_id}")).json()
    assert state["pending_questions"] and not state["busy"]
    assert (await client.get(f"/api/projects/{project_id}/chat")).json()[-1]["kind"] == "questions"

    assert (await client.post(f"/api/projects/{project_id}/answers", json={"answers": []})).status_code == 202
    await wait(client, project_id)
    requirements = (await client.get(f"/api/projects/{project_id}/requirements")).json()
    assert requirements["version"] == 1 and len(requirements["document"]["requirements"]) == 10

    # Answers are only accepted while questions are open.
    assert (await client.post(f"/api/projects/{project_id}/answers", json={"answers": []})).status_code == 409

    doc = requirements["document"]
    doc["requirements"][0]["title"] = "Add task"
    edited = await client.put(f"/api/projects/{project_id}/requirements", json=doc)
    assert edited.json()["version"] == 2

    assert (await client.post(f"/api/projects/{project_id}/approve", json={"phase": "requirements"})).status_code == 202
    await wait(client, project_id)
    design = (await client.get(f"/api/projects/{project_id}/design")).json()
    assert design["model"]["system_name"] == "TaskFlow"
    assert {v["kind"] for v in design["views"]} >= {"use-case", "class", "sequence", "component", "deployment"}

    trace = (await client.get(f"/api/projects/{project_id}/trace")).json()
    row = next(r for r in trace["matrix"] if r["id"] == "REQ-1")
    assert row["use_cases"] == ["UC-1"] and "TaskService" in row["classes"] and row["status"] == "covered"

    history = (await client.get(f"/api/projects/{project_id}/history")).json()
    assert [h["artefact"] for h in history].count("requirements") == 2


async def test_errors(client):
    assert (await client.get("/api/projects/nope")).status_code == 404
    assert (await client.get("/api/projects/../etc")).status_code == 404
    assert (await client.post("/api/projects", json={"name": "", "description": "x"})).status_code == 422
    health = (await client.get("/api/health")).json()
    assert health["mock"] is True
    assert health["agents"]["architect"] == ["mock:fixtures"]


async def test_health_reports_every_provider_so_the_ui_can_list_them(settings):
    app = create_app(settings)            # default router: all real adapters, no key needed to be listed
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        health = (await c.get("/api/health")).json()
    assert {"gemini", "anthropic", "openrouter", "ollama"} <= set(health["providers"])
    assert all({"ok", "detail"} <= set(v) for v in health["providers"].values())
    assert health["providers"]["gemini"]["ok"] is False and "GEMINI_API_KEY" in health["providers"]["gemini"]["detail"]
