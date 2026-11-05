"""One deterministic walk through all seven phases over the HTTP API, the way the UI drives it.

MOCKED: every LLM answer (canned TaskFlow project) and, when Docker is absent, the sandbox (the test enables the
explicitly labelled `local-unsandboxed` runner). REAL: API, orchestrator, phase gates, guarded writer, AST drift
detection, trace graph, change history, pytest execution of the generated tests, deployment file generation.
Not covered here: building a container (needs Docker) and any real LLM.
"""

import httpx
import pytest

from wingman.api import create_app


@pytest.fixture
async def client(settings, router):
    settings.allow_unsandboxed = True
    app = create_app(settings, router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        client.app = app
        yield client


async def step(client, pid, method, path, **kw):
    response = await client.request(method, f"/api/projects/{pid}{path}", **kw)
    assert response.status_code in (200, 202), (path, response.status_code, response.text)
    await client.app.state.orchestrator.join(pid)
    return response.json()


async def test_all_seven_phases_over_http(client):
    created = await client.post("/api/projects", json={"name": "E2E", "description": "A task manager for one person."})
    pid = created.json()["id"]
    await client.app.state.orchestrator.join(pid)

    # P1 requirements: clarify, answer, draft, approve
    await step(client, pid, "POST", "/answers", json={"answers": []})
    await step(client, pid, "POST", "/approve", json={"phase": "requirements"})
    # P2/P3 design: generated, reviewed, approved
    design = (await client.get(f"/api/projects/{pid}/design")).json()
    assert design["review"] is not None and design["model"]["system_name"] == "TaskFlow"
    await step(client, pid, "POST", "/approve", json={"phase": "design"})

    # P4 code
    await step(client, pid, "POST", "/code/generate", json={})
    code = (await client.get(f"/api/projects/{pid}/code")).json()
    assert {f["path"] for f in code["files"]} >= {"taskflow/services.py", "taskflow/main.py"}
    source = (await client.get(f"/api/projects/{pid}/code/file", params={"path": "taskflow/services.py"})).json()["content"]
    assert "class TaskService" in source and "[wingman:" in source
    await step(client, pid, "POST", "/approve", json={"phase": "code"})

    # P5 tests: generate, run (green)
    await step(client, pid, "POST", "/tests/generate", json={})
    await step(client, pid, "POST", "/tests/run")
    tests = (await client.get(f"/api/projects/{pid}/tests")).json()
    assert tests["report"]["ok"] and tests["counts"]["failed"] == 0 and tests["report"]["uncovered"] == []
    await step(client, pid, "POST", "/approve", json={"phase": "tests"})

    # P6 deployment files (container build is not part of this test)
    await step(client, pid, "POST", "/deploy/generate", json={})
    deploy = (await client.get(f"/api/projects/{pid}/deploy")).json()["report"]
    assert "Dockerfile" in deploy["files"] and deploy["verified"] is False
    await step(client, pid, "POST", "/approve", json={"phase": "deploy"})

    # P7 maintenance: hand edit -> drift -> reconcile into the design
    edited = source.replace("    def delete_task(self, task_id: int) -> None:",
                            "    def count_tasks(self) -> int:\n        return len(self.list_tasks(None))\n\n"
                            "    def delete_task(self, task_id: int) -> None:")
    saved = await client.put(f"/api/projects/{pid}/code/file", params={"path": "taskflow/services.py"}, json={"content": edited})
    assert saved.status_code == 200
    await client.app.state.orchestrator.join(pid)
    maintenance = (await client.get(f"/api/projects/{pid}/maintenance")).json()
    assert [i["element"] for i in maintenance["drift"]["items"] if i["kind"] == "extra_method"] == ["TaskService.count_tasks"]
    assert (await client.get(f"/api/projects/{pid}")).json()["meta"]["phases"]["tests"]["status"] == "stale"

    await step(client, pid, "POST", "/maintenance/reconcile", json={"direction": "code_to_design"})
    design = (await client.get(f"/api/projects/{pid}/design")).json()
    service = next(c for c in design["model"]["classes"] if c["name"] == "TaskService")
    assert "count_tasks" in [m["name"] for m in service["methods"]]

    # traceability reaches from requirement to code and tests
    trace = (await client.get(f"/api/projects/{pid}/trace")).json()
    row = next(r for r in trace["matrix"] if r["id"] == "REQ-1")
    assert row["code"] and row["tests"] and row["status"] == "covered"
    history = (await client.get(f"/api/projects/{pid}/maintenance")).json()["changes"]
    assert any(c["kind"] == "code_to_design" for c in history)


async def test_file_api_rejects_path_traversal(client):
    created = await client.post("/api/projects", json={"name": "Sec", "description": "A task manager for one person."})
    pid = created.json()["id"]
    await client.app.state.orchestrator.join(pid)
    for path in ["../wingman.json", "..\\wingman.json", "/etc/passwd", ".wingman/manifest.json", "C:/Windows/win.ini"]:
        assert (await client.get(f"/api/projects/{pid}/code/file", params={"path": path})).status_code == 404
        put = await client.put(f"/api/projects/{pid}/code/file", params={"path": path}, json={"content": "x"})
        assert put.status_code in (400, 404)
    assert (await client.get(f"/api/projects/{pid}/diagrams/..%2Fwingman.svg")).status_code == 404


async def test_phases_cannot_be_skipped(client):
    created = await client.post("/api/projects", json={"name": "Gate", "description": "A task manager for one person."})
    pid = created.json()["id"]
    await client.app.state.orchestrator.join(pid)
    await step(client, pid, "POST", "/code/generate", json={})
    await step(client, pid, "POST", "/tests/generate", json={})
    await step(client, pid, "POST", "/deploy/generate", json={})
    meta = (await client.get(f"/api/projects/{pid}")).json()["meta"]
    assert meta["phases"]["code"]["status"] == "locked" and meta["phases"]["tests"]["status"] == "locked"
    assert (await client.get(f"/api/projects/{pid}/code")).json()["manifest"] is None
    assert (await client.get(f"/api/projects/{pid}/tests")).json()["report"] is None
