"""Evidence is bound to content, not to a version number (root cause of "72/72 passed" vs "0/24 verified").

Observed on the real Sports Booking Manager: the test run was on code v4; generating deployment files wrote code v5 and
v6 (the deployment files are part of the code manifest), and every requirement turned stale although no file the
tests depend on changed. These tests use the mock project (no model call).
"""

from __future__ import annotations

import pytest

from wingman.models.code import CodeManifest, TestReport
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools import evidence
from wingman.tools.plantuml import PlantUMLRenderer

from test_lifecycle import app_file, project_with_tests


@pytest.fixture
def orch(settings, router):
    settings.allow_unsandboxed = True
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router,
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))


def _write_deploy_only_version(orch, project):
    """What _generate_deploy does to the manifest: new deployment files, a new code version."""
    manifest = project.read("code", CodeManifest)
    files = {"Dockerfile": "FROM python:3.12-slim\nUSER app\nCMD [\"python\", \"-m\", \"taskflow\"]\n", "run.sh": "echo\n"}
    infos = {p: {"kind": "deploy", "layer": "deploy", "elements": [], "requirement_ids": []} for p in files}
    manifest, _ = orch._store_files(project, files, infos, overwrite=False, origin="devops", manifest=manifest)
    orch._save_manifest(project, manifest, "devops", "Generated deployment files")


async def test_deployment_files_do_not_invalidate_the_test_run(orch):
    project = await project_with_tests(orch)
    report = project.read("testrun", TestReport)
    assert report.fingerprint and "Dockerfile" not in report.fingerprint
    _write_deploy_only_version(orch, project)
    assert project.meta().versions["code"] == report.code_version + 1
    c = orch._currency(project, report)
    assert c.state == "equivalent" and c.valid and "Dockerfile" in c.ignored and not c.changed
    assert "only deployment files changed" in c.reason
    rows = orch.verification_of(project)["requirements"]
    assert not [r for r in rows if r["status"] == "stale"]
    assert orch.verification_of(project)["tests"]["currency"]["state"] == "equivalent"


async def test_a_comment_only_edit_is_reused_and_says_so(orch):
    project = await project_with_tests(orch)
    report = project.read("testrun", TestReport)
    path = "taskflow/models.py"
    orch.save_code_file(project.id, path, "# Domain model of TaskFlow\n" + app_file(project, path).read_text())
    c = orch._currency(project, report)
    assert c.state == "equivalent" and c.comment_only == [path]
    assert "identical Python syntax tree" in c.reason and "not re-run" in c.reason


async def test_a_behaviour_change_makes_the_run_stale(orch):
    project = await project_with_tests(orch)
    report = project.read("testrun", TestReport)
    path = "taskflow/services.py"
    text = app_file(project, path).read_text()
    orch.save_code_file(project.id, path, text + "\n\nLIMIT = 3\n")
    c = orch._currency(project, report)
    assert c.state == "stale" and c.changed == [path] and not c.valid
    stale = [r for r in orch.verification_of(project)["requirements"] if r["tests"]]
    assert stale and all(r["status"] == "stale" for r in stale if r["results"])


async def test_runs_recorded_before_fingerprints_compare_the_recorded_manifests(orch):
    project = await project_with_tests(orch)
    report = project.read("testrun", TestReport)
    report.fingerprint, report.raw = {}, {}           # as written by older Wingman versions
    _write_deploy_only_version(orch, project)
    assert orch._currency(project, report).state == "equivalent"
    # a real code change: still detected without fingerprints (exact content), comment-only cannot be proven
    path = "taskflow/models.py"
    orch.save_code_file(project.id, path, "# note\n" + app_file(project, path).read_text())
    c = orch._currency(project, report)
    assert c.state == "stale" and path in c.changed


async def test_a_legacy_run_on_the_same_version_notices_an_edit_outside_wingman(orch):
    project = await project_with_tests(orch)
    report = project.read("testrun", TestReport)
    report.fingerprint, report.raw = {}, {}
    assert orch._currency(project, report).state == "current"
    path = app_file(project, "taskflow/services.py")
    path.write_text(path.read_text() + "\nX = 1\n")                    # not through Wingman: no new version
    c = orch._currency(project, report)
    assert c.state == "stale" and "taskflow/services.py" in c.changed


def test_unknown_history_is_stale_never_kept_on_a_guess():
    c = evidence.compare(3, 5, old=None, new={"a.py": "ast:x"})
    assert c.state == "stale" and not c.valid and "cannot be determined" in c.reason
