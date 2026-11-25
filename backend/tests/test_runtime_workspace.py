"""Run & Preview as its own workspace: what the assistant receives on that page, and that the page itself costs nothing.

No Docker and no real AI: sessions are placed in the manager directly and the router is the mock provider."""

from __future__ import annotations

import httpx
import pytest

from wingman import runtime as rt
from wingman.api import create_app
from wingman.store import ProjectStore

from runtime_fixtures import make_project


def _session(project, **extra) -> rt.RuntimeSession:
    return rt.RuntimeSession(
        session_id="s1", project_id=project.id, kind="cli", state="running", entrypoint="notes", code_version=3,
        suggestions=[{"command": "--help", "label": "help", "kind": "help"},
                     {"command": "note list", "label": "note list", "kind": "run"},
                     {"command": "note add", "label": "note add", "kind": "template", "usage": "notes note add [-h] --text TEXT"}],
        history=[rt.CommandRun(id="c1", line="note list", argv=["note", "list"], exit_code=0, stdout="No notes\n"),
                 rt.CommandRun(id="c2", line="note add", argv=["note", "add"], exit_code=2,
                               stderr="error: the following arguments are required: --text\n")],
        **extra)


def test_assistant_context_is_the_recorded_runtime_state(tmp_path):
    store = ProjectStore(tmp_path / "ws")
    project = make_project(store, "Notes")
    manager = rt.RuntimeManager()

    idle = manager.assistant_context(project)
    assert "Application type: cli; entry point: notes" in idle and "Deployment verified: True" in idle
    assert "Preview session: none" in idle

    s = _session(project)
    manager.sessions[manager._key(project)] = s
    text = manager.assistant_context(project)
    assert "Preview session: running" in text and "code version v3" in text
    assert "OUTDATED" not in text                                       # no content hash recorded: not claimed outdated
    assert "note add: notes note add [-h] --text TEXT" in text          # usage from the program's own help
    assert "--help" not in text.split("Commands from the program's help:")[1].split("Last commands")[0]
    assert "$ note add  -> exit 2" in text and "required: --text" in text
    assert "$ note list  -> exit 0" in text

    # outdated: the session's content hash differs from the files now
    s.content_hash = "0" * 64
    assert "OUTDATED" in manager.assistant_context(project)

    # a failed start carries the real error output
    failed = _session(project, error="The application failed at startup.", error_kind="startup",
                      error_output="ModuleNotFoundError: No module named 'missing_dependency_xyz'")
    failed.state = "failed"
    manager.sessions[manager._key(project)] = failed
    text = manager.assistant_context(project)
    assert "Error (startup)" in text and "missing_dependency_xyz" in text


@pytest.fixture
async def client(settings, router):
    app = create_app(settings, router)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        client.app = app
        client.calls = []
        original = router.complete

        async def spy(**kwargs):
            client.calls.append(kwargs["task"])
            client.last = kwargs
            return await original(**kwargs)

        router.complete = spy  # type: ignore[method-assign]
        yield client


async def _project(client) -> str:
    pid = (await client.post("/api/projects", json={"name": "Notes", "description": "A small notes app for the command line."})).json()["id"]
    await client.app.state.orchestrator.join(pid)
    await client.post(f"/api/projects/{pid}/answers", json={"answers": []})
    await client.app.state.orchestrator.join(pid)
    return pid


async def test_a_question_on_run_and_preview_is_answered_with_the_runtime_state(client):
    pid = await _project(client)
    project = client.app.state.orchestrator.store.get(pid)
    manager = client.app.state.runtime
    manager.sessions[manager._key(project)] = _session(project)
    client.calls.clear()

    r = await client.post(f"/api/projects/{pid}/chat", json={"text": "Why did the last command fail?", "context": {"view": "preview"}})
    assert r.status_code == 202
    await client.app.state.orchestrator.join(pid)

    assert client.calls[-1] == "devops.assistant"
    sent = client.last["messages"][0]["content"]
    assert "Run & Preview state (recorded by Wingman)" in sent and "$ note add  -> exit 2" in sent and "required: --text" in sent
    chat = project.chat()
    developer = [m for m in chat if m["role"] == "developer"][-1]
    assert developer["payload"]["context"] == {"view": "preview"}
    assert chat[-1]["agent"] == "devops"
    # the runtime output is sent to the model, not copied into the conversation
    assert "required: --text" not in developer["text"]
    # asking costs no artefact version and runs nothing
    assert project.meta().versions.get("deploy", 0) == 0


async def test_without_the_page_context_the_runtime_state_is_not_sent(client):
    pid = await _project(client)
    project = client.app.state.orchestrator.store.get(pid)
    manager = client.app.state.runtime
    manager.sessions[manager._key(project)] = _session(project)
    client.calls.clear()
    await client.post(f"/api/projects/{pid}/chat", json={"text": "Why did the last command fail?"})
    await client.app.state.orchestrator.join(pid)
    assert "devops.explain" not in client.calls
    assert all("Run & Preview state" not in str(m.get("content")) for m in client.last["messages"])


async def test_chat_context_accepts_only_known_pages(client):
    pid = await _project(client)
    r = await client.post(f"/api/projects/{pid}/chat", json={"text": "hi", "context": {"view": "../admin"}})
    assert r.status_code == 422
    r = await client.post(f"/api/projects/{pid}/chat", json={"text": "hi", "context": {"requirement_id": "../etc"}})
    assert r.status_code == 422


async def test_opening_run_and_preview_makes_no_ai_call(client):
    pid = await _project(client)
    client.calls.clear()
    for _ in range(3):                                   # the page and the sidebar poll the status
        assert (await client.get(f"/api/projects/{pid}/runtime")).status_code == 200
    assert client.calls == []
