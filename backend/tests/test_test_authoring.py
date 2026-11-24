"""P5 authoring and read models (scenarios 1, 4, 5, 13): the generated tests are visible before any run, a developer can
add a test by hand (validated, diffed, approved, never application code), AI tests can be requested for exactly the
selected criteria through the existing Change Studio flow, and criterion evidence is honest (E1/E3).
All on the mock project: no model call.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from wingman.api import create_app
from wingman.models.code import CodeManifest, TestReport
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tests_authoring import TargetedTestsIn, TestDraftIn, apply, inventory, preview, selected_gaps, targeted_request
from wingman.tools.plantuml import PlantUMLRenderer

from test_lifecycle import app_file, project_with_code, project_with_tests
from test_workflow import run

NEW_TEST = '''import pytest


@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 1)
def test_added_by_hand():
    assert 1 + 1 == 2
'''


@pytest.fixture
def orch(settings, router):
    settings.allow_unsandboxed = True
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router,
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))


# --- scenario 1: generated, never run ----------------------------------------------------------------------------

async def test_generated_tests_are_listed_before_any_run(orch):
    project = await project_with_code(orch)
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    await run(orch, project, lambda: orch.generate_tests(project.id))
    assert project.read("testrun", TestReport) is None                     # nothing ran
    inv = inventory(orch, project)
    assert inv["files"] and inv["total"] == sum(len(m["tests"]) for m in inv["files"]) > 0
    assert all(m["path"].startswith("tests/") and not m["path"].endswith("conftest.py") for m in inv["files"])
    assert inv["functional_with_tests"] >= 1 and inv["criteria_total"] > 0
    # the mock suite has requirement markers but no criterion markers: reported as such, never inferred into "marked"
    assert inv["criteria_marked"] == sum(1 for c in inv["criteria"]) == 0


# --- scenario 4: a test added by hand ----------------------------------------------------------------------------

async def test_a_manual_test_is_validated_diffed_and_only_written_on_apply(orch):
    project = await project_with_tests(orch)
    path = "tests/unit/test_manual.py"
    p = preview(orch, project, path, NEW_TEST)
    assert not p["errors"] and not p["exists"] and "+def test_added_by_hand" in p["diff"]
    assert not app_file(project, path).exists()                             # preview writes nothing
    with pytest.raises(FileExistsError):                                    # stale preview: file appeared meanwhile
        apply(orch, project, TestDraftIn(path=path, content=NEW_TEST, base_sha="deadbeef"))
    result = apply(orch, project, TestDraftIn(path=path, content=NEW_TEST, base_sha=p["base_sha"]))
    assert result["tests"] == ["test_added_by_hand"] and app_file(project, path).read_text() == NEW_TEST
    entry = next(f for f in project.read("code", CodeManifest).files if f.path == path)
    assert entry.kind == "test" and entry.requirement_ids == ["REQ-1"] and entry.origin == "developer-edit"
    assert project.meta().phases["tests"].status == "stale"                 # earlier results are no longer the evidence
    assert any(c["kind"] == "test_added" for c in project._read_jsonl("changes.jsonl"))
    await run(orch, project, lambda: orch.run_tests(project.id))
    report = project.read("testrun", TestReport)
    assert any(c.id.endswith("test_manual.py::test_added_by_hand") and c.outcome == "passed" for c in report.cases)
    crit = next(c for c in orch.test_quality_of(project).criteria if c.requirement_id == "REQ-1" and c.index == 1)
    assert any(t.endswith("test_added_by_hand") for t in crit.tests) and crit.status == "passed"


async def test_the_manual_path_never_writes_application_code_or_broken_tests(orch):
    project = await project_with_tests(orch)
    before = app_file(project, "taskflow/models.py").read_text()
    for path, content, needle in [
        ("taskflow/models.py", NEW_TEST, "test module under tests/"),
        ("tests/../taskflow/x.py", NEW_TEST, "test module under tests/"),
        ("tests/test_broken.py", "def test_x(:\n", "does not parse"),
        ("tests/test_empty.py", "X = 1\n", "defines no test"),
        ("tests/test_unknown.py", NEW_TEST.replace("REQ-1\")\n@", "REQ-999\")\n@"), "unknown requirement"),
        ("tests/test_crit.py", NEW_TEST.replace('"REQ-1", 1', '"REQ-1", 99'), "does not exist"),
    ]:
        errors = preview(orch, project, path, content)["errors"]
        assert any(needle in e for e in errors), (path, errors)
        with pytest.raises(ValueError):
            apply(orch, project, TestDraftIn(path=path, content=content))
    assert app_file(project, "taskflow/models.py").read_text() == before


# --- scenario 5 / 13: AI tests for exactly the selected criteria -------------------------------------------------

async def test_targeted_ai_tests_only_receive_the_selected_gaps(orch, monkeypatch):
    project = await project_with_tests(orch)
    gap = next((g for g in orch.test_quality_of(project).gaps if g.kind == "criterion_untested"), None)
    if gap is None:   # make one: drop the criterion markers of REQ-1#1
        pytest.skip("the mock suite marks every criterion")
    seen = {}
    from wingman.agents.tester import Tester
    original = Tester.improve_tests

    async def spy(self, design, requirements, entry, gaps, existing, module):
        seen["gaps"] = gaps
        return await original(self, design, requirements, entry, gaps, existing, module)

    monkeypatch.setattr(Tester, "improve_tests", spy)
    text = targeted_request(project, TargetedTestsIn(criteria=[f"{gap.requirement_id}#{gap.criterion}"]))
    assert selected_gaps(text) == ({(gap.requirement_id, gap.criterion)}, set())
    plan = orch.create_change(project.id, "tests", text)
    await orch.join(project.id)
    plan = orch.get_change(project, plan.id)
    assert len(seen["gaps"]) == 1 and f"{gap.requirement_id} criterion {gap.criterion}" in seen["gaps"][0]
    assert all(c.path.startswith("tests/") for c in plan.code_changes)        # never application code


async def test_a_targeted_request_for_covered_criteria_makes_no_ai_call(orch):
    project = await project_with_tests(orch)
    covered = next(c for c in orch.test_quality_of(project).criteria if c.status == "passed")
    calls = project.meta().cost.calls
    plan = orch.create_change(project.id, "tests", targeted_request(
        project, TargetedTestsIn(criteria=[f"{covered.requirement_id}#{covered.index}"])))
    await orch.join(project.id)
    plan = orch.get_change(project, plan.id)
    assert plan.resolution_options == ["close"] and "already have linked tests" in plan.understanding
    assert project.meta().cost.calls == calls and not plan.code_changes


def test_a_targeted_request_needs_existing_criteria(tmp_path):
    class P:
        def read(self, *_):
            return None
    with pytest.raises(ValueError):
        targeted_request(P(), TargetedTestsIn(criteria=["REQ-9#1"]))


# --- E1: why the real project showed 0/57 criteria with passing evidence ----------------------------------------

async def test_criterion_evidence_survives_a_deployment_only_code_version(orch):
    """Real cause (Sports Booking Manager, docs/final/testing.md): the markers were correct; the run on code v4 was
    treated as stale because v5/v6 only added deployment files, so every criterion fell to "stale" (0 passing)."""
    project = await project_with_tests(orch)
    before = {(c.requirement_id, c.index): c.status for c in orch.test_quality_of(project).criteria}
    assert "passed" in before.values()
    manifest = project.read("code", CodeManifest)
    files = {"Dockerfile": "FROM python:3.12-slim\n", "run.sh": "echo\n"}
    infos = {p: {"kind": "deploy", "layer": "deploy", "elements": [], "requirement_ids": []} for p in files}
    manifest, _ = orch._store_files(project, files, infos, overwrite=False, origin="devops", manifest=manifest)
    orch._save_manifest(project, manifest, "devops", "Generated deployment files")
    after = {(c.requirement_id, c.index): c.status for c in orch.test_quality_of(project).criteria}
    assert after == before
    # a behaviour change still makes them stale
    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text() + "\n\nCHANGED = 1\n")
    assert {c.status for c in orch.test_quality_of(project).criteria if c.tests} <= {"stale", "not_run"}


async def test_criteria_whose_tests_could_not_run_are_blocked_not_failed(orch):
    project = await project_with_tests(orch)
    report = project.read("testrun", TestReport)
    for c in report.cases:
        c.outcome, c.message = "error", "failed on setup with \"ModuleNotFoundError: No module named 'jinja2'\""
        c.traceback = "E   ModuleNotFoundError: No module named 'jinja2'"
    project.write("testrun", report, agent="tester", summary="simulated")
    statuses = {c.status for c in orch.test_quality_of(project).criteria if c.tests}
    assert statuses == {"blocked"}


# --- API -------------------------------------------------------------------------------------------------------

async def test_the_authoring_endpoints(settings, router):
    settings.allow_unsandboxed = True
    client = TestClient(create_app(settings, router))
    orch = client.app.state.orchestrator
    project = await project_with_tests(orch)
    inv = client.get(f"/api/projects/{project.id}/tests/inventory").json()
    assert inv["total"] > 0
    first = inv["files"][0]["path"]
    assert client.get(f"/api/projects/{project.id}/tests/file", params={"path": first}).json()["content"]
    assert client.get(f"/api/projects/{project.id}/tests/file", params={"path": "taskflow/models.py"}).status_code == 400
    body = {"path": "tests/test_api_added.py", "content": NEW_TEST}
    prev = client.post(f"/api/projects/{project.id}/tests/draft/preview", json=body).json()
    assert prev["diff"] and not prev["errors"]
    assert client.post(f"/api/projects/{project.id}/tests/draft/apply", json=body | {"base_sha": "x"}).status_code == 409
    assert client.post(f"/api/projects/{project.id}/tests/draft/apply", json=body | {"base_sha": prev["base_sha"]}).status_code == 200
    assert client.post(f"/api/projects/{project.id}/tests/targeted", json={"criteria": ["REQ-404#1"]}).status_code == 422
