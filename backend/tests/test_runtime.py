"""Run & Preview: runtime sessions on real Docker (fixtures in runtime_fixtures.py), plus unit and guard tests.

No AI call anywhere: the router is never touched by the runtime."""

from __future__ import annotations

import asyncio
import json
import shutil
import urllib.request

import pytest
from fastapi.testclient import TestClient

from wingman import runtime as rt
from wingman.api import create_app
from wingman.api_runtime import allowed_origin
from wingman.models.code import TestReport
from wingman.store import ProjectStore

from runtime_fixtures import make_project


# ------------------------------------------------------------------ units (no Docker)

def test_commands_are_argument_arrays_never_shell_strings():
    assert rt.parse_command('note add --text "a; rm -rf / && echo $HOME"', "notes") == [
        "note", "add", "--text", "a; rm -rf / && echo $HOME"]
    assert rt.parse_command("python -m notes note list", "notes") == ["note", "list"]
    assert rt.parse_command("notes note list", "notes") == ["note", "list"]
    with pytest.raises(rt.RuntimeError_):
        rt.parse_command('note add --text "unclosed', "notes")
    with pytest.raises(rt.RuntimeError_):
        rt.parse_command("x " * 70, "notes")


def test_suggestions_come_only_from_the_programs_help():
    assert rt.help_subcommands("usage: notes [-h] {note,tag} ...\n") == ["note", "tag"]
    assert rt.help_subcommands("usage: x [-h] {ok,$(evil)} ...") == []          # unsafe tokens: nothing at all
    assert not rt.usage_needs_arguments("usage: notes note list [-h]\n\nx", "note list")
    assert rt.usage_needs_arguments("usage: notes note add [-h] --text TEXT\n\nx", "note add")


def test_the_origin_guard_refuses_other_origins(settings, router):
    client = TestClient(create_app(settings, router))
    pid = client.post("/api/projects", json={"name": "Guard", "description": "A small app to check the origin guard."}).json()["id"]
    r = client.post(f"/api/projects/{pid}/runtime/launch", headers={"Origin": "http://127.0.0.1:49999"})
    assert r.status_code == 403                                         # a previewed page cannot start anything
    r = client.post("/api/projects", json={"name": "Other", "description": "Another small test application."}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    assert allowed_origin("http://testserver", "testserver") and allowed_origin("http://localhost:5173", "x")
    r = client.post(f"/api/projects/{pid}/runtime/launch")              # same origin (no Origin header)
    assert r.status_code == 409 and "deployment files" in r.json()["detail"]
    assert client.post(f"/api/projects/{pid}/runtime/nope/stop").status_code == 404
    assert client.post(f"/api/projects/{pid}/runtime/reset", json={}).status_code == 422


# ------------------------------------------------------------------ Docker

def _docker() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        code, *_ = asyncio.run(rt.exec2("docker", "info", timeout=20))
    except Exception:
        return False
    return code == 0


docker = pytest.mark.skipif(not _docker(), reason="Docker daemon not available")


@pytest.fixture
def store(tmp_path):
    return ProjectStore(tmp_path / "ws")


@pytest.fixture
async def manager():
    m = rt.RuntimeManager()
    yield m
    for s in list(m.sessions.values()):
        if s.container:
            await rt.exec2("docker", "rm", "-f", s.container, timeout=30)
        await rt.exec2("docker", "volume", "rm", "-f", s.volume, timeout=30)       # test data never lingers
        await rt.exec2("docker", "rmi", "-f", s.image, timeout=60)


async def _launched(manager, project):
    session = await manager.launch(project)
    await manager.wait(project)
    return session


@pytest.mark.docker
@docker
async def test_a_cli_runs_real_commands_with_persistent_isolated_data(store, manager):
    project = make_project(store, "Notes CLI")
    other = make_project(store, "Other notes")
    versions_before = dict(project.meta().versions)
    s = await _launched(manager, project)
    assert s.state == "running", (s.error, s.error_output)
    commands = {x["command"]: x for x in s.suggestions}
    assert "--help" in commands and commands["note list"]["kind"] == "run"            # derived from the real help
    assert commands["note add"]["kind"] == "template" and "--text TEXT" in commands["note add"]["usage"]

    r = await manager.run_command(project, s.session_id, "note list")
    assert r.exit_code == 0 and r.stdout.strip() == "No notes"
    r = await manager.run_command(project, s.session_id, 'note add --text "Court 1; rm -rf /"')
    assert r.exit_code == 0 and "Added note: Court 1; rm -rf /" in r.stdout          # literal argument, no shell
    r = await manager.run_command(project, s.session_id, "note list")
    assert "Court 1; rm -rf /" in r.stdout                                           # persists across invocations
    r = await manager.run_command(project, s.session_id, 'note add --text " "')
    assert r.exit_code == 2 and "must not be empty" in r.stderr and r.stdout == ""   # stderr kept apart
    r = await manager.run_command(project, s.session_id, "note fly")
    assert r.exit_code == 2 and "invalid choice" in r.stderr
    assert s.state == "running"                                                      # a bad command is not a failure

    # another project has its own data
    o = await _launched(manager, other)
    assert (await manager.run_command(other, o.session_id, "note list")).stdout.strip() == "No notes"
    assert manager.volume(project) != manager.volume(other)

    # nothing in Wingman changed: no artefact version, no evidence
    assert project.meta().versions == versions_before

    # stop is idempotent; a stopped session runs nothing; relaunch keeps the data; reset removes only the preview data
    assert (await manager.stop(project, s.session_id)).state == "stopped"
    assert (await manager.stop(project, s.session_id)).state == "stopped"
    with pytest.raises(rt.RuntimeError_):
        await manager.run_command(project, s.session_id, "note list")
    s2 = await _launched(manager, project)
    assert s2.reused_image                                                           # same content: no rebuild
    assert "Court 1" in (await manager.run_command(project, s2.session_id, "note list")).stdout
    await manager.reset_data(project)
    s3 = await _launched(manager, project)
    assert (await manager.run_command(project, s3.session_id, "note list")).stdout.strip() == "No notes"
    assert "Court 1" not in (await manager.run_command(other, o.session_id, "note list")).stdout
    assert (project.dir / "app" / "notes" / "__main__.py").exists()                  # source untouched
    events = [e["action"] for e in project._read_jsonl("runtime.jsonl")]
    assert {"launch_requested", "ready", "command", "stopped", "reset"} <= set(events)
    assert not any("Court" in json.dumps(e) for e in project._read_jsonl("runtime.jsonl"))   # arguments not logged
    await manager.reset_data(other)
    await manager.reset_data(project)


@pytest.mark.docker
@docker
async def test_concurrent_launches_and_refresh_reuse_one_session(store, manager):
    project = make_project(store, "Notes twice")
    a, b = await asyncio.gather(manager.launch(project), manager.launch(project))
    assert a.session_id == b.session_id
    await manager.wait(project)
    assert (await manager.launch(project)).session_id == a.session_id                # "browser refresh"
    with pytest.raises(KeyError):
        await manager.run_command(project, "guessed-session-id", "note list")


@pytest.mark.docker
@docker
async def test_a_code_change_makes_the_running_preview_outdated_without_touching_test_evidence(store, manager):
    project = make_project(store, "Notes versions")
    project.write("testrun", TestReport(runner="docker", ok=True, code_version=0), agent="tester", summary="fixture")
    s = await _launched(manager, project)
    status = await manager.status(project)
    assert not status["outdated"] and status["session"]["state"] == "running"
    main = project.dir / "app" / "notes" / "__main__.py"
    main.write_text(main.read_text().replace("No notes", "Nothing yet"))
    assert (await manager.status(project))["outdated"]
    s2 = await _launched(manager, project)                                           # rebuild and relaunch
    assert s2.session_id != s.session_id and s2.image != s.image and s2.content_hash != s.content_hash
    assert (await manager.run_command(project, s2.session_id, "note list")).stdout.strip() == "Nothing yet"
    assert project.meta().versions["testrun"] == 1                                   # evidence untouched
    await manager.reset_data(project)
    await rt.exec2("docker", "rmi", "-f", s.image, timeout=60)                       # the superseded version's image


@pytest.mark.docker
@docker
async def test_a_cli_that_cannot_start_fails_with_evidence(store, manager):
    project = make_project(store, "Broken CLI", broken=True)
    s = await _launched(manager, project)
    assert s.state == "failed" and s.error_kind == "startup" and s.exit_code == 1
    assert "missing_dependency_xyz" in s.error_output


@pytest.mark.docker
@docker
async def test_a_web_app_is_served_on_localhost_and_stops_cleanly(store, manager):
    project = make_project(store, "Greeter", kind="web")
    s = await _launched(manager, project)
    assert s.state == "running", (s.error, s.error_output)
    assert s.url.startswith("http://127.0.0.1:")
    page = urllib.request.urlopen(s.url, timeout=5).read().decode()
    assert "<h1>Greeter</h1>" in page
    assert "addEventListener" in urllib.request.urlopen(s.url + "static/app.js", timeout=5).read().decode()
    req = urllib.request.Request(s.url + "api/greet", data=b'{"name": "Ana"}', headers={"content-type": "application/json"})
    assert json.loads(urllib.request.urlopen(req, timeout=5).read())["message"].startswith("Hello, Ana!")
    code, out, _, _ = await rt.exec2("docker", "inspect", "-f",
                                     "{{.Config.User}}|{{.HostConfig.Memory}}|{{.HostConfig.PidsLimit}}|{{json .HostConfig.CapDrop}}|{{json .HostConfig.PortBindings}}|{{.HostConfig.Privileged}}|{{json .Mounts}}",
                                     s.container, timeout=10)
    user, memory, pids, caps, ports, privileged, mounts = out.strip().split("|")
    assert user == "app" and memory == str(512 * 1024 * 1024) and pids == "256" and "ALL" in caps
    assert '"HostIp":"127.0.0.1"' in ports and privileged == "false"
    assert "docker.sock" not in mounts and "/var/run" not in mounts                  # no host socket, no host paths
    code, env, _, _ = await rt.exec2("docker", "exec", s.container, "env", timeout=10)
    assert "API_KEY" not in env and "OPENROUTER" not in env                          # no Wingman secrets inside
    logs = await manager.logs(project, s.session_id)
    assert "GET /" in logs["stdout"] + logs["stderr"]
    await manager.stop(project, s.session_id)
    with pytest.raises(Exception):
        urllib.request.urlopen(s.url, timeout=3)                                     # gone after stop
    code, *_ = await rt.exec2("docker", "inspect", s.container or "wingman-preview-" + s.session_id[:12], timeout=10)
    assert code != 0                                                                 # container removed


@pytest.mark.docker
@docker
async def test_a_web_app_that_crashes_at_startup_is_reported_and_cleaned_up(store, manager):
    project = make_project(store, "Broken web", kind="web", broken=True)
    s = await _launched(manager, project)
    assert s.state == "failed" and s.error_kind == "startup"
    assert "GREETER_SECRET" in s.error_output
    code, *_ = await rt.exec2("docker", "inspect", "wingman-preview-" + s.session_id[:12], timeout=10)
    assert code != 0                                                                 # no container left behind


@pytest.mark.docker
@docker
async def test_a_crash_while_running_is_detected(store, manager):
    project = make_project(store, "Greeter crash", kind="web")
    s = await _launched(manager, project)
    assert s.state == "running"
    await rt.exec2("docker", "kill", s.container, timeout=20)
    status = await manager.status(project)
    assert status["session"]["state"] == "failed" and status["session"]["error_kind"] == "crash"


@pytest.mark.docker
@docker
async def test_idle_sessions_expire_and_orphans_are_removed(store, manager, monkeypatch):
    project = make_project(store, "Greeter idle", kind="web")
    s = await _launched(manager, project)
    s.last_activity -= rt.IDLE_S + 1
    await manager.sweep(project)
    assert s.state == "expired"
    code, *_ = await rt.exec2("docker", "inspect", s.container, timeout=10)
    assert code != 0
    # a container left by a previous process (backend restart) is removed on start
    code, out, _, _ = await rt.exec2("docker", "run", "-d", "--label", rt.LABEL, "python:3.12-slim", "sleep", "60", timeout=60)
    assert code == 0
    assert await rt.RuntimeManager().cleanup_orphans() >= 1
    code, *_ = await rt.exec2("docker", "inspect", out.strip(), timeout=10)
    assert code != 0
