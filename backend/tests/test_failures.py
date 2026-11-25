"""Root-cause analysis of failing tests, dependency preflight and recovery without AI.

Real: grouping, classification, preflight analysis (with recorded or synthetic environment probes), requirement
states, the declare-dependency and prepare-environment flows (Docker build mocked here; the real build is in the
docker-marked test at the end). Mocked: every LLM answer. `tests/fixtures/library_testrun/` is a copy of the real
Library test report (60 tests, DeepSeek-generated project) and its requirements.txt; the original is not touched.
"""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path

import pytest

from wingman.models.code import TestCaseResult, TestReport
from wingman.models.testing import PreflightReport
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools import failures, preflight, sandbox
from wingman.tools.plantuml import PlantUMLRenderer

from test_lifecycle import app_file, project_with_code, project_with_tests
from test_workflow import run

FIXTURE = Path(__file__).parent / "fixtures" / "library_testrun"
REQS = [f"REQ-{i}" for i in range(1, 26)]


def library_report() -> TestReport:
    return TestReport.model_validate_json((FIXTURE / "report.json").read_text(encoding="utf-8"))


def library_files() -> list[str]:
    return (FIXTURE / "files.txt").read_text(encoding="utf-8").split()


def case(name, outcome, message="", traceback="", reqs=(), file="tests/test_x.py") -> TestCaseResult:
    return TestCaseResult(id=f"{file}::{name}", name=name, outcome=outcome, message=message, traceback=traceback,
                          requirement_ids=list(reqs), file=file)


def missing(module, test="tests/test_web.py", n=0):
    return case(f"test_{module}_{n}", "error", f"failed on setup with \"ModuleNotFoundError: No module named '{module}'\"",
                f"{test}:21: in app_client\n    import app.main as main\napp/main.py:11: in <module>\n    import {module}\n"
                f"E   ModuleNotFoundError: No module named '{module}'", reqs=[f"REQ-{n % 3 + 1}"], file=test)


def assertion(name, got, reqs=("REQ-9",)):
    return case(name, "failed", f"AssertionError: assert {got} == 200",
                f"tests/test_api.py:30: in {name}\n    assert r.status_code == 200\nE   AssertionError: assert {got} == 200\n"
                f"E    +  where {got} = <Response [{got}]>.status_code", reqs=reqs, file="tests/test_api.py")


FILES = ["app/__init__.py", "app/main.py", "app/services.py", "requirements.txt", "tests/test_web.py", "tests/test_api.py"]


# --- the real Library run ---------------------------------------------------------------------------------------

def test_the_real_library_run_has_two_root_causes_not_56_problems():
    a = failures.analyse(library_report(), library_files(), None, current_code_version=3, requirement_ids=REQS)
    assert a.summary == {"total": 60, "collection_errors": 0, "executed": 60, "previous_collected": 0, "previous_version": 0, "passed": 4, "failed": 4, "errors": 52, "skipped": 0, "failed_assertions": 1,
                         "could_not_run": 55, "affected": 56, "groups": 2,
                         "shared_causes": 1, "probable_shared": 0, "individual": 1}
    env, wrong = a.groups
    assert env.sharing == "shared" and env.certainty == "confirmed"
    assert wrong.sharing == "individual" and wrong.certainty == "likely"
    assert "1 shared cause (confirmed by evidence), 1 individual failure" in a.headline
    assert env.key == "missing-module:jinja2" and env.category == "environment" and len(env.test_ids) == 55
    assert env.phases == {"setup": 52, "call": 3}                       # 3 tests import the app inside the test body
    assert "library_management_system/main.py" in env.files and env.confidence == "high"
    assert wrong.category == "assertion" and wrong.test_ids == ["tests/unit/test_models_and_auth.py::test_verify_password_against_hash"]
    assert "one environment problem explains 55 of them" in a.headline


def test_requirements_blocked_by_the_environment_are_not_reported_as_failing():
    a = failures.analyse(library_report(), library_files(), None, current_code_version=3, requirement_ids=REQS)
    assert a.requirements["REQ-21"] == "failing"                        # its assertion really ran and failed
    assert a.requirements["REQ-1"] == "blocked_environment"             # 4 tests, none could run
    assert list(a.requirements.values()).count("blocked_environment") == 24
    assert "verified" not in a.requirements.values()


# --- classification -----------------------------------------------------------------------------------------------

def test_one_missing_dependency_shared_by_fifty_tests_is_one_group():
    report = TestReport(runner="docker", cases=[missing("jinja2", n=i) for i in range(50)] + [case("test_ok", "passed")])
    a = failures.analyse(report, FILES, None, requirement_ids=["REQ-1", "REQ-2", "REQ-3"])
    assert len(a.groups) == 1 and len(a.groups[0].test_ids) == 50
    assert a.summary["could_not_run"] == 50 and a.summary["failed_assertions"] == 0
    assert set(a.requirements.values()) == {"blocked_environment"}


def test_two_independent_missing_dependencies_are_two_groups():
    report = TestReport(runner="docker", cases=[missing("jinja2", n=i) for i in range(3)] + [missing("yaml", n=i) for i in range(2)])
    keys = [g.key for g in failures.analyse(report, FILES).groups]
    assert keys == ["missing-module:jinja2", "missing-module:yaml"]


def test_a_fixture_failure_is_test_infrastructure():
    c = case("t", "error", "failed on setup with \"FileNotFoundError: seed.json\"",
             "tests/conftest.py:12: in seeded\n    open('seed.json')\nE   FileNotFoundError: [Errno 2] No such file: 'seed.json'")
    g = failures.analyse(TestReport(runner="docker", cases=[c]), FILES).groups[0]
    assert g.category == "infrastructure" and g.action == "review_tests" and not g.ai_needed


def test_an_application_that_fails_while_starting_is_an_application_error():
    c = case("t", "error", "failed on setup with \"NameError: name 'Settings' is not defined\"",
             "tests/test_web.py:21: in app_client\n    import app.main\napp/main.py:8: in <module>\n    cfg = Settings()\n"
             "E   NameError: name 'Settings' is not defined")
    g = failures.analyse(TestReport(runner="docker", cases=[c]), FILES).groups[0]
    assert g.category == "application" and g.key.startswith("app-error:NameError:app/main.py")
    assert g.ai_needed and g.needs_approval


def test_assertion_failures_are_never_merged_even_with_equal_messages():
    report = TestReport(runner="docker", cases=[assertion("test_a", 404), assertion("test_b", 404)])
    groups = failures.analyse(report, FILES).groups
    assert len(groups) == 2 and all(g.category == "assertion" for g in groups)


def test_mixed_environment_and_assertion_failures_put_the_shared_blocker_first():
    report = TestReport(runner="docker", cases=[assertion("test_a", 500)] + [missing("jinja2", n=i) for i in range(4)])
    a = failures.analyse(report, FILES, requirement_ids=["REQ-1", "REQ-9"])
    assert [g.category for g in a.groups] == ["environment", "assertion"]
    assert a.requirements["REQ-9"] == "failing" and a.requirements["REQ-1"] == "blocked_environment"


def test_a_collection_error_is_infrastructure():
    c = case("", "error", "collection failure", "tests/test_api.py:3: in <module>\n    from app import nothing\n"
             "E   SyntaxError: invalid syntax")
    g = failures.analyse(TestReport(runner="docker", cases=[c]), FILES).groups[0]
    assert g.category == "infrastructure"


def test_a_missing_project_module_is_an_application_problem():
    c = missing("app.repositories")
    c.message = c.message.replace("app.repositories", "app.repositories")
    g = failures.analyse(TestReport(runner="docker", cases=[c]), FILES).groups[0]
    assert g.category == "application" and g.key == "missing-local-module:app.repositories"


def test_a_failure_without_traceback_is_unknown_not_guessed():
    g = failures.analyse(TestReport(runner="docker", cases=[case("t", "failed")]), FILES).groups[0]
    assert g.category == "unknown" and g.confidence == "low"


def test_repeated_identical_failures_share_one_fingerprint_despite_noise():
    a = case("t1", "failed", "", "app/db.py:4: in connect\nE   sqlite3.OperationalError: unable to open /tmp/wingman-run-ab12/x.db at 0x7f12")
    b = case("t2", "failed", "", "app/db.py:9: in connect\nE   sqlite3.OperationalError: unable to open /tmp/wingman-run-cd34/x.db at 0x7f99")
    groups = failures.analyse(TestReport(runner="docker", cases=[a, b]), FILES).groups
    assert len(groups) == 1 and groups[0].category == "environment"


def test_stale_evidence_is_not_presented_as_current():
    report = TestReport(runner="docker", code_version=2, cases=[case("t", "passed", reqs=["REQ-1"])])
    a = failures.analyse(report, FILES, current_code_version=3, requirement_ids=["REQ-1", "REQ-2"])
    assert a.stale and a.requirements == {"REQ-1": "stale", "REQ-2": "unverified"}


def test_all_green_and_skipped_counts_are_exact():
    report = TestReport(runner="docker", cases=[case("a", "passed", reqs=["REQ-1"]), case("b", "skipped", reqs=["REQ-2"])])
    a = failures.analyse(report, FILES, requirement_ids=["REQ-1", "REQ-2"])
    assert a.summary["skipped"] == 1 and a.groups == [] and a.requirements == {"REQ-1": "verified", "REQ-2": "not_run"}
    assert a.headline.startswith("All 1 tests passed") or a.headline.startswith("All")


# --- preflight ----------------------------------------------------------------------------------------------------

LIB_PROBE = {"python": "3.12.16", "dists": ["fastapi", "uvicorn", "pytest", "httpx", "starlette"],
             "modules": {"fastapi": ["fastapi"], "uvicorn": ["uvicorn"], "pytest": ["pytest"], "httpx": ["httpx"],
                         "starlette": ["starlette"]}}
SOURCES = {"app/main.py": "import os\nfrom fastapi import FastAPI\nfrom jinja2 import Environment\nfrom app import services\n",
           "app/services.py": "try:\n    import ujson as json\nexcept ImportError:\n    import json\n",
           "tests/test_web.py": "import pytest\nimport httpx\n"}


def test_a_declared_dependency_missing_in_the_environment_is_blocking_and_needs_no_new_declaration():
    r = preflight.analyse(SOURCES, FILES, "fastapi\nuvicorn\njinja2\npython-multipart\n", LIB_PROBE, "img", "base")
    kinds = {(i.kind, i.module or i.distribution, i.severity) for i in r.issues}
    assert ("not_installed", "jinja2", "blocking") in kinds
    assert ("not_installed", "python-multipart", "blocking") in kinds      # declared, needed at runtime by FastAPI forms
    assert not any(i.module in ("os", "app", "pytest", "httpx") for i in r.issues)   # stdlib, local and test tooling
    assert any(i.module == "ujson" and i.severity == "info" for i in r.issues)       # optional import
    assert not r.ok


def test_an_undeclared_import_is_mapped_through_installed_metadata_never_guessed():
    sources = {"app/main.py": "import yaml\nimport totally_unknown_mod\n"}
    r = preflight.analyse(sources, FILES, "fastapi\n", LIB_PROBE, "img", "base")
    by_module = {i.module: i for i in r.issues if i.module}
    assert by_module["yaml"].kind == "not_declared" and by_module["yaml"].distribution == "pyyaml"  # from PyYAML's metadata
    assert by_module["totally_unknown_mod"].kind == "unresolved" and by_module["totally_unknown_mod"].distribution == ""


def test_requirement_lines_that_could_execute_or_fetch_anything_are_refused():
    valid, refused = preflight.parse_requirements("jinja2>=3\n-e git+https://x/y\nhttps://evil/x.whl\n--index-url http://x\nfoo @ file:///tmp/x\n")
    assert valid == ["jinja2>=3"] and len(refused) == 4
    text = preflight.dockerfile("wingman-sandbox:1", valid)
    assert 'RUN ["pip", "install", "--no-cache-dir", "--disable-pip-version-check", "jinja2>=3"]' in text


def test_the_environment_tag_changes_with_the_declared_requirements():
    assert preflight.environment_tag("b", ["jinja2"]) != preflight.environment_tag("b", ["jinja2", "pyyaml"])
    assert preflight.environment_tag("b", ["a", "b"]) == preflight.environment_tag("b", ["b", "a"])


# --- flows on the mock project ------------------------------------------------------------------------------------

@pytest.fixture
def orch(settings, router):
    settings.allow_unsandboxed = True
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router,
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))


def no_model(monkeypatch):
    """Fail the test if anything asks a model."""
    from wingman.agents.tester import Tester

    async def boom(*a, **k):
        raise AssertionError("an AI call was made")
    monkeypatch.setattr(Tester, "diagnose", boom)


async def test_diagnosing_environment_failures_makes_no_ai_call(orch, monkeypatch):
    project = await project_with_tests(orch)
    report = TestReport(runner="docker", code_version=project.meta().versions["code"],
                        cases=[missing("jinja2", n=i) for i in range(5)])
    project.write("testrun", report, agent="tester", summary="synthetic")
    no_model(monkeypatch)
    calls = project.meta().cost.calls
    await run(orch, project, lambda: orch.diagnose(project.id))
    assert project.meta().cost.calls == calls
    assert "Deterministic analysis (no AI)" in project.chat()[-1]["text"]


async def test_the_same_failures_are_not_diagnosed_twice_for_the_same_code(orch):
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text().replace('raise ValueError("The title must not be empty.")', "pass"))
    await run(orch, project, lambda: orch.run_tests(project.id))
    await run(orch, project, lambda: orch.diagnose(project.id))
    calls = project.meta().cost.calls
    await run(orch, project, lambda: orch.diagnose(project.id))
    assert project.meta().cost.calls == calls
    assert "already diagnosed" in project.chat()[-1]["text"]


async def test_a_blocking_preflight_stops_the_run_and_says_what_is_missing(orch, monkeypatch):
    project = await project_with_code(orch)
    req = app_file(project, "requirements.txt")
    req.write_text(req.read_text() + "jinja2-not-installed-anywhere\n")
    before = project.meta().versions.get("testrun", 0)
    await run(orch, project, lambda: orch.run_tests(project.id))
    assert project.meta().versions.get("testrun", 0) == before            # no misleading 0-test report recorded
    assert project.meta().phases["tests"].status == "blocked"
    pf = project.read("preflight", PreflightReport)
    assert any(i.kind == "not_installed" and i.distribution == "jinja2-not-installed-anywhere" for i in pf.blocking)


async def test_declaring_a_dependency_needs_the_current_code_version_and_is_versioned(orch, monkeypatch):
    project = await project_with_code(orch)
    main = app_file(project, "taskflow/main.py")
    main.write_text("import yaml\n" + main.read_text())
    await orch._preflight(project)
    pf = project.read("preflight", PreflightReport)
    assert any(i.kind == "not_declared" and i.distribution == "pyyaml" for i in pf.issues)
    with pytest.raises(KeyError):
        orch.declare_dependency(project.id, "requests-made-up", project.meta().versions["code"])   # not a finding
    with pytest.raises(ValueError):
        orch.declare_dependency(project.id, "pyyaml", project.meta().versions["code"] - 1)         # stale proposal
    version = project.meta().versions["code"]
    await run(orch, project, lambda: orch.declare_dependency(project.id, "pyyaml", version))
    assert "pyyaml" in app_file(project, "requirements.txt").read_text().splitlines()
    assert project.meta().versions["code"] == version + 1


async def test_a_failed_environment_build_changes_nothing_and_says_so(orch, monkeypatch):
    project = await project_with_code(orch)

    async def docker_ok(_settings):
        return sandbox.RunnerStatus("docker", True, "test")

    async def build_fails(base, tag, reqs, timeout=900):
        return False, "ERROR: No matching distribution found for nonexistent-pkg"
    monkeypatch.setattr(sandbox, "select_runner", docker_ok)
    monkeypatch.setattr(sandbox, "build_environment", build_fails)
    code = project.meta().versions["code"]
    await run(orch, project, lambda: orch.prepare_environment(project.id))
    msg = project.chat()[-1]
    assert msg["kind"] == "error" and "nothing changed" in msg["text"] and "No matching distribution" in msg["text"]
    assert project.meta().versions["code"] == code


async def test_a_successful_environment_build_is_used_for_the_next_run(orch, monkeypatch):
    project = await project_with_code(orch)
    built = {}

    async def docker_ok(_settings):
        return sandbox.RunnerStatus("docker", True, "test")

    async def build_ok(base, tag, reqs, timeout=900):
        built["tag"], built["reqs"] = tag, reqs
        return True, "ok"

    async def exists(image):
        return image == built.get("tag")

    async def probe(image):
        return {"python": "3.12", "dists": ["fastapi", "uvicorn", "pytest", "httpx", "starlette", "pydantic"],
                "modules": {"fastapi": ["fastapi"], "uvicorn": ["uvicorn"], "pydantic": ["pydantic"]}}
    monkeypatch.setattr(sandbox, "select_runner", docker_ok)
    monkeypatch.setattr(sandbox, "build_environment", build_ok)
    monkeypatch.setattr(sandbox, "image_exists", exists)
    monkeypatch.setattr(sandbox, "probe_image", probe)
    await run(orch, project, lambda: orch.prepare_environment(project.id))
    assert built["tag"].startswith("wingman-sandbox-env:")
    assert project.read("preflight", PreflightReport).environment == "project"
    assert project.read("preflight", PreflightReport).image == built["tag"]


# --- the real build (needs Docker and network for pip during the build only) -------------------------------------

def _docker() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        return asyncio.run(sandbox.docker_status("wingman-sandbox:1")).available
    except Exception:
        return False


@pytest.mark.docker
@pytest.mark.skipif(not _docker(), reason="Docker daemon or sandbox image not available")
async def test_a_project_environment_really_provides_jinja2_and_tests_stay_offline():
    base = "wingman-sandbox:1"
    before = await sandbox.probe_image(base)
    assert "jinja2" not in before["modules"]                               # the original cause, measured
    reqs = ["jinja2", "python-multipart"]
    tag = preflight.environment_tag(base, reqs)
    if not await sandbox.image_exists(tag):
        ok, log = await sandbox.build_environment(base, tag, reqs)
        if not ok and ("Could not find a version" in log or "network" in log.lower() or "resolve" in log.lower()):
            pytest.skip("no network for the build")
        assert ok, log
    after = await sandbox.probe_image(tag)
    assert "jinja2" in after["modules"] and "multipart" in after["modules"] or "python_multipart" in after["modules"]
    report = preflight.analyse({"app/main.py": "from jinja2 import Environment\nfrom fastapi import FastAPI\n"},
                               ["app/main.py", "requirements.txt"], "fastapi\njinja2\npython-multipart\n", after, tag, "project")
    assert report.ok, [i.detail for i in report.issues]
    code, out, _ = await sandbox._exec(*sandbox.docker_command(tag, str(FIXTURE), "wingman-net-check")[:-(len(sandbox._PYTEST) + 1)],
                                       tag, "python", "-c", "import socket; socket.create_connection(('pypi.org', 443), 3)",
                                       timeout=30)
    assert code != 0                                                       # still no network when tests run


def test_the_verification_engine_reports_blocked_not_failing():
    from wingman.tools.failures import outcome_status
    local = preflight.local_roots(FILES)
    assert outcome_status([missing("jinja2", n=1), case("ok", "passed")], local) == "blocked"
    assert outcome_status([missing("jinja2", n=1), assertion("t", 500)], local) == "failing"
    assert outcome_status([case("ok", "passed")], local) == "verified"


def test_one_application_defect_hit_in_setup_and_in_test_bodies_is_one_cause():
    tb = "\n".join(["tests/test_web.py:21: in app_client", "    main.create_app()",
                    "app/repositories.py:40: in _connection_of", "    raise AttributeError(",
                    "E   AttributeError: UnitOfWork does not expose a sqlite3 connection attribute"])
    setup = [case(f"s{i}", "error", "failed on setup with \"AttributeError: UnitOfWork ...\"", tb) for i in range(4)]
    body = [case(f"b{i}", "failed", "AttributeError: UnitOfWork ...", tb.replace("in app_client", "in test_x")) for i in range(2)]
    groups = failures.analyse(TestReport(runner="docker", cases=setup + body), FILES).groups
    assert len(groups) == 1 and len(groups[0].test_ids) == 6 and groups[0].phases == {"setup": 4, "call": 2}
    assert groups[0].category == "application" and groups[0].action == "diagnose_code"


def test_a_timed_out_run_is_a_cause_of_its_own():
    report = TestReport(runner="docker", error="Timed out after 120s (killed).", cases=[case("a", "passed")])
    a = failures.analyse(report, FILES)
    assert [g.key for g in a.groups] == ["run:timeout"] and a.groups[0].category == "infrastructure"


# --- B6: a NoneType AttributeError in the test body does not prove the test is wrong -------------------------------

def test_a_none_value_in_the_test_is_not_declared_a_test_defect():
    tb = "\n".join(["tests/test_booking.py:40: in test_cancel", "    assert booking.status == 'cancelled'",
                    "E   AttributeError: 'NoneType' object has no attribute 'status'"])
    cases = [case(f"t{i}", "failed", "AttributeError: 'NoneType' object has no attribute 'status'", tb) for i in range(3)]
    g, = failures.analyse(TestReport(runner="docker", cases=cases), FILES).groups
    assert g.category != "test_quality" and "wrongly" not in g.title
    assert g.certainty == "possible" and "application" in g.explanation and "does not decide" in g.explanation
    assert g.sharing == "probable"                       # same error text, no common application frame: not "confirmed"
    assert g.ai_needed                                   # a diagnosis can look at both sides


def test_a_missing_attribute_on_a_real_object_is_only_a_possible_contract_mismatch():
    tb = "\n".join(["tests/test_booking.py:40: in test_x", "    svc.cancel_all()",
                    "E   AttributeError: 'BookingService' object has no attribute 'cancel_all'"])
    g, = failures.analyse(TestReport(runner="docker", cases=[case("t", "failed", "AttributeError: ...", tb)]), FILES).groups
    assert g.category == "test_quality" and g.title.startswith("Possible") and g.certainty == "possible"
    assert g.sharing == "individual"


def test_an_application_defect_shared_by_several_tests_is_a_confirmed_shared_cause():
    tb = "\n".join(["tests/test_web.py:21: in test_a", "    main.create_app()",
                    "app/repositories.py:40: in _connection_of", "    raise AttributeError(",
                    "E   AttributeError: UnitOfWork does not expose a sqlite3 connection attribute"])
    a = failures.analyse(TestReport(runner="docker", cases=[case(f"b{i}", "failed", "AttributeError", tb) for i in range(3)]), FILES)
    assert a.groups[0].sharing == "shared" and a.groups[0].certainty == "confirmed"
    assert a.summary["shared_causes"] == 1 and "1 failure group: 1 shared cause" in a.headline
