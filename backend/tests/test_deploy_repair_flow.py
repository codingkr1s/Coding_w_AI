"""P6 guided repair, end to end through the orchestrator (Docker replaced by recorded outcomes; the real Docker run of
the same repair is in test_deploy_diagnosis.py). Scenario 10 (approval, targeted change, rebuild, verify), scenario 12
(a deployment-only change keeps the functional test evidence), scenario 18 (outcome is not "success")."""

from __future__ import annotations

import pytest

from wingman import lifecycle
from wingman.models.code import DeployCheck, DeployReport, TestReport

from test_deploy_diagnosis import PROBE, TRACE
from test_evidence_currency import orch  # noqa: F401  (fixture)
from test_lifecycle import app_file, project_with_tests
from test_workflow import run


@pytest.fixture
def docker(monkeypatch):
    """Docker as observed: first the startup fails, after the repair everything passes."""
    state = {"runs": 0, "dockerfiles": []}

    async def fake_checks(spec, app_dir, image_name, docker_image):
        state["runs"] += 1
        dockerfile = (app_dir / "Dockerfile").read_text()
        state["dockerfiles"].append(dockerfile)
        fixed = "WORKDIR /data" in dockerfile.split("USER app")[0].split("COPY . .")[-1]
        if not fixed:
            return [DeployCheck(name="docker build", status="passed", detail="tag"),
                    DeployCheck(name="container starts and answers", status="failed", detail=TRACE)]
        return [DeployCheck(name="docker build", status="passed", detail="tag"),
                DeployCheck(name="container starts and answers", status="passed", detail="exit 0"),
                DeployCheck(name="data persists across container runs", status="passed", detail="app.db"),
                DeployCheck(name="invalid arguments are rejected cleanly", status="passed", detail="exit 2")]

    async def fake_probe(tag, data_dir):
        return PROBE

    monkeypatch.setattr(lifecycle, "docker_checks", fake_checks)
    monkeypatch.setattr(lifecycle, "probe_image", fake_probe)
    return state


async def _deployed(orch):
    project = await project_with_tests(orch)
    await run(orch, project, lambda: orch.approve(project.id, "tests"))
    await run(orch, project, lambda: orch.generate_deploy(project.id))
    # The observed (pre-fix) Dockerfile: no WORKDIR in the data volume.
    path = app_file(project, "Dockerfile")
    path.write_text(path.read_text().replace("ENV PYTHONPATH=/srv/app\nWORKDIR /data\n", ""))
    return project


async def test_a_failed_startup_is_diagnosed_and_repaired_only_after_approval(orch, docker):
    project = await _deployed(orch)
    assert orch.deploy_status(project)["stage"] == "files_ready"
    tests_before = project.read("testrun", TestReport)

    await run(orch, project, lambda: orch.validate_deploy(project.id))
    report = project.read("deploy", DeployReport)
    assert report.validated and not report.verified and report.outcome == "Image built. Application startup failed."
    status = orch.deploy_status(project)
    assert status["stage"] == "failed" and status["label"] == "Image built. Application startup failed."
    assert project.meta().phases["deploy"].note == "Image built. Application startup failed."   # not "Checks failed"
    d = report.diagnosis
    assert d["cause"] == "workdir_not_writable" and d["confidence"] == "confirmed"
    repair = d["repair"]
    assert repair["files"] and "Dockerfile" in repair["diffs"]
    assert "WORKDIR /data" not in app_file(project, "Dockerfile").read_text().split("COPY . .")[-1]  # nothing applied yet

    await run(orch, project, lambda: orch.apply_deploy_repair(project.id, "wrong-id"))
    assert docker["runs"] == 1                                                  # unknown repair: nothing happens

    await run(orch, project, lambda: orch.apply_deploy_repair(project.id, repair["id"]))
    report = project.read("deploy", DeployReport)
    assert docker["runs"] == 2 and report.verified and report.diagnosis is None
    assert report.repair_history and report.repair_history[-1]["id"] == "run_in_data_dir"
    assert orch.deploy_status(project)["stage"] == "verified"
    dockerfile = app_file(project, "Dockerfile").read_text()
    assert "USER app" in dockerfile and dockerfile.index("WORKDIR /data") < dockerfile.index("USER app")
    changes = project._read_jsonl("changes.jsonl")
    assert any(c["kind"] == "deploy_repair" for c in changes)

    # scenario 12: the repair changed only deployment files -> functional test evidence is still valid (reused)
    c = orch._currency(project, tests_before)
    assert c.valid and "Dockerfile" in c.ignored
    assert project.meta().phases["tests"].status != "stale"


async def test_editing_a_deployment_file_makes_only_the_deployment_stale(orch, docker):
    project = await _deployed(orch)
    await run(orch, project, lambda: orch.validate_deploy(project.id))
    orch.save_code_file(project.id, "run.sh", app_file(project, "run.sh").read_text() + "# note\n")
    status = orch.deploy_status(project)
    assert status["stage"] == "stale" and status["changed"] == ["run.sh"] and "run.sh" in status["reason"]
    assert project.meta().phases["tests"].status != "stale"
    assert project.meta().phases["deploy"].status == "stale"
