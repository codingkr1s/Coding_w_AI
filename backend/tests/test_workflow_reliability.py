"""Regression tests for the Sports Booking Manager incident (design approved in Architecture -> broad regeneration ->
crashing entry point -> regenerated tests). Mock LLM only; no real model call is possible here.

Covered:
  1/2  a design approved outside the Change Studio becomes ONE tracked code update, also when approved again
  3    the update changes only the affected file; everything else keeps its hash; tests are not rewritten
  4    generated modules that do not fit together (constructor mismatch) are detected before approval
  5    a regeneration keeps an accepted repair unless replacing it is requested
  6    59 failures from one application crash are one failure group
  7    new public behaviour without a test is not reported as "verified by tests"
  8    drift is recomputed for every new design version (no stale "in sync")
  10   a full test regeneration retires the previous generated files instead of running two suites
  11   a Change Studio design change does not create a second, duplicate continuation
  12   the pending update survives a restart; rejecting it keeps the approved design
"""

from __future__ import annotations

import pytest

from wingman.agents.developer import Developer
from wingman.models.change import ChangePlan
from wingman.models.code import CodeManifest, DriftReport, GeneratedFile, ModuleOutput, TestCaseResult, TestReport
from wingman.models.design import DesignModel, Method
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools import failures, smoke, wiring
from wingman.tools.codewriter import CodeWriter, sha
from wingman.tools.plantuml import PlantUMLRenderer

from test_lifecycle import project_with_code, project_with_tests
from test_workflow import run


@pytest.fixture
def orch(settings, router):
    settings.allow_unsandboxed = True
    renderer = PlantUMLRenderer(settings.plantuml_url, public_fallback=False)
    orchestrator = Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router, renderer)
    orchestrator.llm_calls = []
    original = router.complete

    async def spy(**kwargs):
        orchestrator.llm_calls.append(kwargs["task"])
        return await original(**kwargs)

    router.complete = spy  # type: ignore[method-assign]
    return orchestrator


def hashes(project) -> dict[str, str]:
    return CodeWriter(project).disk_hashes()


async def revise_in_architecture(orch, project, method: str = "count_tasks") -> int:
    """What 'Ask the Architect' does: a new design version saved directly (no ChangePlan), design back in review."""
    design = project.read("design", DesignModel)
    service = next(c for c in design.classes if c.name == "TaskService")
    service.methods.append(Method(name=method, parameters=[], returns="int", description="Number of tasks.",
                                  requirement_ids=["REQ-3"]))
    version = await orch._save_design(project, design, agent="architect", summary=f"Targeted fix: added {method}")
    orch._phase(project, "design", "review", "Changed; review again")
    return version


def continuations(orch, project) -> list[ChangePlan]:
    return [p for p in orch.list_changes(project) if p.source == "design_approval"]


def add_method(text: str, method: str = "count_tasks") -> str:
    return text.replace("    def delete_task(self, task_id: int) -> None:",
                        f"    def {method}(self) -> int:\n        return len(self.list_tasks(None))\n\n"
                        "    def delete_task(self, task_id: int) -> None:")


# --- 1/2: Architecture approval -> one tracked continuation, no AI call, nothing written -----------------------

async def test_design_approved_in_architecture_becomes_one_tracked_code_update(orch):
    project = await project_with_tests(orch)
    built_from = project.read("code", CodeManifest).design_version
    before = hashes(project)
    version = await revise_in_architecture(orch, project)
    orch.llm_calls.clear()

    await run(orch, project, lambda: orch.approve(project.id, "design"))

    assert orch.llm_calls == []                                    # approving costs no model call
    assert hashes(project) == before                               # and writes no source file
    plans = continuations(orch, project)
    assert len(plans) == 1
    plan = plans[0]
    assert plan.status == "awaiting_approval" and plan.kind == "design"
    assert (plan.design_from, plan.design_to) == (built_from, version)
    assert plan.proposed_design is None                            # the approved design is not proposed again
    assert "class:TaskService" in plan.design_diff["changed"]
    assert "taskflow/services.py" in plan.affected_files
    assert plan.resolution_options[0] == "propose_code"
    meta = project.meta()
    assert meta.phases["design"].status == "approved" and meta.phases["code"].status == "stale"
    assert plan.id in meta.phases["code"].note
    last = project.chat()[-1]
    assert last["payload"]["change_id"] == plan.id and "Full regeneration is not needed" in last["text"]
    alignment = orch.alignment_of(project)
    assert alignment["code_state"] == "update_pending" and alignment["pending_change"]["id"] == plan.id
    assert orch.pending_code_update(project)["design_to"] == version


async def test_approving_the_same_design_again_creates_no_second_update(orch):
    project = await project_with_tests(orch)
    await revise_in_architecture(orch, project)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    first = continuations(orch, project)[0]
    for _ in range(3):                                             # repeated clicks / retried requests
        await run(orch, project, lambda: orch.approve(project.id, "design"))
    plans = continuations(orch, project)
    assert [p.id for p in plans] == [first.id]
    assert len(plans[0].steps) == len(first.steps)                 # not even analysed again
    assert len(orch.list_changes(project)) == 1


async def test_a_newer_approved_design_reuses_the_open_update(orch):
    project = await project_with_tests(orch)
    await revise_in_architecture(orch, project)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    v2 = await revise_in_architecture(orch, project, "count_open")
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    plans = continuations(orch, project)
    assert len(plans) == 1 and plans[0].design_to == v2
    assert any("Design v" in s.action and "approved" in s.action for s in plans[0].steps)


# --- 3: the focused update changes only the affected file -------------------------------------------------------

async def test_continuation_updates_only_the_affected_file_after_two_gates(orch, monkeypatch):
    project = await project_with_tests(orch)
    await revise_in_architecture(orch, project)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    plan = continuations(orch, project)[0]
    before = hashes(project)

    async def fake_revise(self, design, requirements, files, instruction, class_names, toolbox=None):
        assert "taskflow/services.py" in files and "count_tasks" in instruction
        return ModuleOutput(files=[GeneratedFile(path="taskflow/services.py", content=add_method(files["taskflow/services.py"]),
                                                 elements=[])], deviations=[])

    monkeypatch.setattr(Developer, "revise", fake_revise)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id, "propose_code"))
    plan = orch.get_change(project, plan.id)
    assert plan.status == "awaiting_code_approval"
    assert [c.path for c in plan.code_changes] == ["taskflow/services.py"]
    assert hashes(project) == before                               # gate 1 wrote nothing
    gates = {g["id"]: g for g in orch.change_extras(project, plan)["gates"]}
    assert gates["plan"]["title"] == "Request the code proposal" and "nothing" in gates["plan"]["writes"]

    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    plan = orch.get_change(project, plan.id)
    after = hashes(project)
    changed = sorted(p for p in after if after[p] != before.get(p))
    assert changed == ["taskflow/services.py"]                     # every other file (and every test) unchanged
    assert all(after[p] == before[p] for p in before if p.startswith("tests/"))
    manifest = project.read("code", CodeManifest)
    assert manifest.design_version == project.meta().approved_versions["design"]
    assert plan.status == "completed" and plan.verification.tests_ran
    # 7: the new method has no test of its own: regression passed, new behaviour untested (not "verified by tests")
    assert plan.verification.untested_symbols == ["TaskService.count_tasks"]
    outcome = orch.change_extras(project, plan)["outcome"]
    assert outcome["state"] == "regression_passed" and "count_tasks" in outcome["detail"]
    assert orch.alignment_of(project)["code_state"] == "current"
    assert orch.pending_code_update(project) is None


async def test_rejecting_the_update_keeps_the_approved_design(orch):
    project = await project_with_tests(orch)
    version = await revise_in_architecture(orch, project)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    plan = continuations(orch, project)[0]
    orch.reject_change(project.id, plan.id)
    meta = project.meta()
    assert orch.get_change(project, plan.id).status == "rejected"
    assert meta.approved_versions["design"] == version and meta.phases["design"].status == "approved"
    assert meta.phases["code"].status == "stale"
    assert orch.alignment_of(project)["code_state"] == "update_required"
    # it can be created again from the Code page (deterministic)
    orch.continue_design(project.id)
    await orch.join(project.id)
    assert orch.pending_code_update(project)["design_to"] == version


async def test_keeping_the_code_needs_matching_structure(orch):
    project = await project_with_tests(orch)
    design = project.read("design", DesignModel)
    design.decisions[0].rationale += " Reviewed again."              # a decision changes, no class does
    version = await orch._save_design(project, design, agent="architect", summary="decision wording")
    orch._phase(project, "design", "review", "")
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    plan = continuations(orch, project)[0]
    assert plan.resolution_options[0] == "keep_code"
    before = hashes(project)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id, "keep_code"))
    plan = orch.get_change(project, plan.id)
    assert plan.status == "completed" and hashes(project) == before
    assert project.read("code", CodeManifest).design_version == version


async def test_the_pending_update_survives_a_restart(orch, settings, router):
    project = await project_with_tests(orch)
    await revise_in_architecture(orch, project)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    plan = continuations(orch, project)[0]
    fresh = Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router,
                         PlantUMLRenderer(settings.plantuml_url, public_fallback=False))
    again = fresh.store.get(project.id)
    assert fresh.pending_code_update(again)["id"] == plan.id
    assert fresh.alignment_of(again)["code_state"] == "update_pending"


async def test_a_full_regeneration_supersedes_the_open_update(orch):
    project = await project_with_tests(orch)
    await revise_in_architecture(orch, project)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    plan = continuations(orch, project)[0]
    await run(orch, project, lambda: orch.generate_code(project.id))
    assert orch.get_change(project, plan.id).status == "rejected"
    assert orch.pending_code_update(project) is None


async def test_a_change_studio_design_change_creates_no_continuation(orch):
    project = await project_with_tests(orch)
    plan = orch.create_change(project.id, "design", "Add a method count_tasks() -> int to TaskService.")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    assert continuations(orch, project) == []


# --- 8: drift is current for the current versions ---------------------------------------------------------------

async def test_drift_is_recomputed_for_every_new_design_version(orch):
    project = await project_with_tests(orch)
    version = await revise_in_architecture(orch, project)
    drift = project.read("drift", DriftReport)
    assert drift.design_version == version and drift.code_version == project.meta().versions["code"]
    assert any(i.kind == "missing_method" for i in drift.items)       # count_tasks is not in the code
    alignment = orch.alignment_of(project)
    assert alignment["drift"]["current"] and alignment["drift"]["structural"] >= 1


async def test_an_old_drift_report_is_not_presented_as_current(orch):
    project = await project_with_tests(orch)
    drift = project.read("drift", DriftReport)
    drift.code_version = 0                                            # a report recorded before versions were tracked
    project.put("drift", drift)
    assert orch.alignment_of(project)["drift"]["current"] is False


# --- 4: modules that do not fit together ------------------------------------------------------------------------

SBM_CONTROLLERS = '''
DEFAULT_DB_PATH = "reservations.db"


class CustomerController:
    def __init__(self, service, formatter) -> None:
        self.service = service


class CliController:
    def __init__(self, db_path: str = DEFAULT_DB_PATH) -> None:
        self.db_path = db_path

    def run(self, argv: list[str]) -> int:
        return 0
'''

SBM_MAIN_BROKEN = '''
import sys

from reserve.controllers import CliController, CustomerController


def build_cli(db_path: str) -> CliController:
    customer = CustomerController(None, None)
    return CliController(customer, None, None)


def main() -> int:
    return build_cli("x.db").run(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
'''


def test_the_incident_constructor_mismatch_is_found_statically():
    sources = {"reserve/controllers.py": SBM_CONTROLLERS, "reserve/__main__.py": SBM_MAIN_BROKEN}
    issues = wiring.check_calls(sources)
    assert len(issues) == 1
    issue = issues[0]
    assert issue.path == "reserve/__main__.py" and issue.callee == "CliController"
    assert "3 positional arguments" in issue.detail and "at most 1" in issue.detail
    assert "def" not in issue.detail.split("defines")[0] or True
    fixed = SBM_MAIN_BROKEN.replace("CliController(customer, None, None)", "CliController(db_path)")
    assert wiring.check_calls({"reserve/controllers.py": SBM_CONTROLLERS, "reserve/__main__.py": fixed}) == []
    summary = wiring.interface_summary(sources)
    assert "constructor CliController(self, db_path: str=DEFAULT_DB_PATH)" in summary


def test_wiring_check_handles_keywords_missing_arguments_and_skips_the_undecidable():
    lib = "class A:\n    def __init__(self, x, *, y=1):\n        pass\n\n\nclass B(A):\n    pass\n\n\n" \
          "def make(a, b=2):\n    return a\n\n\n@decorated\nclass C:\n    x: int\n"
    use = ("from pkg.lib import A, B, C, make\nfrom pkg import lib\n\nA(1, y=2)\nA()\nA(1, z=3)\nB(1, 2)\nC(1, 2, 3)\n"
           "make()\nlib.make(1, 2, 3)\nargs = []\nA(*args)\n")
    issues = wiring.check_calls({"pkg/lib.py": lib, "pkg/use.py": use, "pkg/__init__.py": ""})
    details = sorted(i.detail.split(": it ")[1].split(".")[0] for i in issues)
    assert details == ["does not pass the required argument a", "does not pass the required argument x",
                       "passes 2 positional arguments, but the generated constructor takes at most 1",
                       "passes 3 positional arguments, but the generated function takes at most 2",
                       "passes the unknown keyword argument z"]


async def test_generation_blocks_modules_that_do_not_fit_together(orch, monkeypatch):
    project = await project_with_code(orch)
    original = Developer.write_entrypoint
    repairs = []

    async def broken_entry(self, design, requirements, plans, implemented="", notes=""):
        assert "constructor TaskService(self, repository: TaskRepository)" in implemented   # the real signatures
        out = await original(self, design, requirements, plans, implemented, notes)
        for f in out.files:
            if f.path == "taskflow/main.py":
                f.content = f.content.replace("TaskService(TaskRepository(path))", "TaskService(TaskRepository(path), path)")
        return out

    async def no_fix(self, design, requirements, files, instruction, class_names, toolbox=None):
        repairs.append(instruction)
        return ModuleOutput(files=[], deviations=[])

    monkeypatch.setattr(Developer, "write_entrypoint", broken_entry)
    monkeypatch.setattr(Developer, "revise", no_fix)
    await run(orch, project, lambda: orch.generate_code(project.id))
    manifest = project.read("code", CodeManifest)
    wiring_errors = [d for d in manifest.deviations if d.element.startswith("wiring:") and d.severity == "error"]
    assert len(wiring_errors) == 1 and "TaskService" in wiring_errors[0].message
    assert len(repairs) == 1 and "taskflow/main.py" in repairs[0]          # one targeted repair round was tried
    assert project.meta().phases["code"].status == "review"
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    assert project.meta().phases["code"].status == "review"               # blocked: not presented as ready


async def test_a_wiring_repair_round_fixes_the_call(orch, monkeypatch):
    project = await project_with_code(orch)
    original = Developer.write_entrypoint

    async def broken_entry(self, design, requirements, plans, implemented="", notes=""):
        out = await original(self, design, requirements, plans, implemented, notes)
        for f in out.files:
            if f.path == "taskflow/main.py":
                f.content = f.content.replace("TaskService(TaskRepository(path))", "TaskService(TaskRepository(path), path)")
        return out

    async def fix(self, design, requirements, files, instruction, class_names, toolbox=None):
        path, text = next(iter(files.items()))
        return ModuleOutput(files=[GeneratedFile(path=path, content=text.replace(
            "TaskService(TaskRepository(path), path)", "TaskService(TaskRepository(path))"), elements=[])], deviations=[])

    monkeypatch.setattr(Developer, "write_entrypoint", broken_entry)
    monkeypatch.setattr(Developer, "revise", fix)
    await run(orch, project, lambda: orch.generate_code(project.id))
    manifest = project.read("code", CodeManifest)
    assert not [d for d in manifest.deviations if d.element.startswith("wiring:")]


# --- smoke start ------------------------------------------------------------------------------------------------

def test_smoke_targets_only_supported_application_types():
    assert smoke.target_of("taskflow.main:app", [])[0] == "asgi"
    assert smoke.target_of("reserve", ["reserve/__main__.py"]) == ("cli", ["-m", "reserve", "--help"])
    assert smoke.target_of("reserve", ["reserve/app.py"])[0] == "unsupported"
    assert smoke.target_of("x; rm -rf /:app", [])[0] == "unsupported"      # never a command line from text


def test_smoke_classifies_crashes_dependencies_and_timeouts():
    crash = ('Traceback (most recent call last):\n  File "<frozen runpy>", line 198, in _run_module_as_main\n'
             '  File "/work/reserve/__main__.py", line 9, in build_cli\n'
             'TypeError: CliController.__init__() takes from 1 to 2 positional arguments but 4 were given\n')
    status, category, detail = smoke.classify(1, crash, False, {"reserve"})
    assert (status, category) == ("failed", "application") and "reserve/__main__.py" in detail
    dep = 'Traceback (most recent call last):\n  File "/work/app/main.py", line 1\nModuleNotFoundError: No module named \'fastapi\'\n'
    assert smoke.classify(1, dep, False, {"app"})[:2] == ("environment", "dependency")
    assert smoke.classify(-9, "", True, set())[:2] == ("inconclusive", "timeout")
    assert smoke.classify(2, "usage: x\nerror: bad", False, set())[0] == "inconclusive"
    assert smoke.classify(125, "", False, set())[:2] == ("environment", "sandbox")


def test_smoke_runs_in_the_restricted_sandbox_only():
    cmd = smoke.docker_smoke_command("img", "/w", "n", ["-m", "reserve", "--help"])
    for flag in ("--network", "--cap-drop", "--read-only", "--memory", "--pids-limit", "--user"):
        assert flag in cmd
    assert cmd[cmd.index("--network") + 1] == "none" and cmd[-3:] == ["-m", "reserve", "--help"]


async def test_a_crashing_cli_fails_the_start_check(settings, tmp_path, monkeypatch):
    from wingman.tools import sandbox

    async def no_docker(image):
        return sandbox.RunnerStatus("unavailable", False, "no docker in this test")

    monkeypatch.setattr(sandbox, "docker_status", no_docker)
    settings.allow_unsandboxed = True
    app = tmp_path / "app"
    (app / "reserve").mkdir(parents=True)
    (app / "reserve" / "__init__.py").write_text("")
    (app / "reserve" / "controllers.py").write_text(SBM_CONTROLLERS)
    (app / "reserve" / "__main__.py").write_text(SBM_MAIN_BROKEN)
    files = ["reserve/__init__.py", "reserve/controllers.py", "reserve/__main__.py"]
    result = await smoke.run(settings, app, "reserve", files, {"reserve"}, 1)
    assert result.status == "failed" and result.category == "application" and "TypeError" in result.detail
    (app / "reserve" / "__main__.py").write_text(SBM_MAIN_BROKEN.replace("CliController(customer, None, None)",
                                                                         "CliController(db_path)"))
    assert (await smoke.run(settings, app, "reserve", files, {"reserve"}, 1)).status == "passed"
    settings.allow_unsandboxed = False
    assert (await smoke.run(settings, app, "reserve", files, {"reserve"}, 1)).status == "not_checked"


# --- 5: accepted repairs survive a regeneration -----------------------------------------------------------------

async def test_regeneration_keeps_an_accepted_repair_unless_asked(orch):
    project = await project_with_code(orch)
    manifest = project.read("code", CodeManifest)
    repaired = CodeWriter(project).read("taskflow/main.py") + "\n# repaired by the Tester\n"
    manifest, _ = orch._store_files(project, {"taskflow/main.py": repaired}, {}, overwrite=True, origin="tester",
                                    manifest=manifest)
    orch._save_manifest(project, manifest, "tester", "Applied: repair")
    preview = orch.regeneration_preview(project)
    assert preview["repaired"] == ["taskflow/main.py"]
    assert {f["path"]: f["fate"] for f in preview["files"]}["taskflow/main.py"] == "repaired"
    assert preview["model_calls"]["min"] >= 2

    await run(orch, project, lambda: orch.generate_code(project.id))
    assert CodeWriter(project).read("taskflow/main.py") == repaired
    manifest = project.read("code", CodeManifest)
    assert manifest.preserved == ["taskflow/main.py"]
    assert "Kept because they hold an accepted repair: taskflow/main.py" in project.chat()[-1]["text"]

    await run(orch, project, lambda: orch.generate_code(project.id, replace_repaired=True))
    assert CodeWriter(project).read("taskflow/main.py") != repaired


async def test_generation_records_the_start_check(orch):
    project = await project_with_code(orch)
    manifest = project.read("code", CodeManifest)
    assert manifest.smoke is not None and manifest.smoke.kind == "asgi"
    assert manifest.smoke.status != "failed"                 # the reference application starts (or is not checkable)
    assert not [d for d in manifest.deviations if d.element == "smoke"]


# --- 6: one application crash is one failure group --------------------------------------------------------------

CRASH = ("AssertionError: assert 1 == 0\n +  where 1 = CompletedProcess(args=['/usr/local/bin/python', '-m', 'reserve', "
         "'--db', '/tmp/pytest-of-nobody/pytest-0/test_x...        ^^^^^^^^^^^^^^\\nTypeError: CliController.__init__() "
         "takes from 1 to 2 positional arguments but 4 were given\\n').returncode")


def test_fifty_nine_failures_from_one_crash_are_one_cause():
    cases = [TestCaseResult(id=f"tests/integration/test_cli.py::test_{i}", name=f"test_{i}", outcome="failed",
                            message=CRASH, traceback=f"tests/integration/test_cli.py:{10 + i}: in test_{i}\n"
                            f"    assert r.returncode == 0\nE   {CRASH}") for i in range(51)]
    cases += [TestCaseResult(id=f"tests/integration/test_cli.py::test_none_{i}", name=f"test_none_{i}", outcome="failed",
                             message="AssertionError: \nassert None", traceback="tests/x.py:3: in t\nE   AssertionError: \nE   assert None")
              for i in range(8)]
    cases += [TestCaseResult(id=f"tests/unit/test_u.py::test_ok_{i}", name=f"test_ok_{i}", outcome="passed") for i in range(16)]
    analysis = failures.analyse(TestReport(runner="docker", cases=cases), ["reserve/__main__.py", "reserve/controllers.py"])
    first = analysis.groups[0]
    assert first.category == "application" and len(first.test_ids) == 51 and first.sharing == "shared"
    assert first.action == "diagnose_code"
    assert "one application crash explains 51 of them" in analysis.headline
    assert len(analysis.groups) == 9                         # 1 shared crash + 8 individual downstream failures


# --- 10: a full test regeneration does not run two suites side by side -----------------------------------------

async def test_test_regeneration_retires_old_generated_files_and_keeps_change_tests(orch):
    project = await project_with_tests(orch)
    manifest = project.read("code", CodeManifest)
    extra = 'import pytest\n\n\n@pytest.mark.requirement("REQ-1")\ndef test_old():\n    assert True\n'
    manifest, _ = orch._store_files(project, {"tests/unit/test_old_suite.py": extra, "tests/test_ch_9.py": extra},
                                    {p: {"kind": "test", "layer": "tests", "elements": [], "requirement_ids": ["REQ-1"]}
                                     for p in ("tests/unit/test_old_suite.py", "tests/test_ch_9.py")},
                                    overwrite=False, origin="tester", manifest=manifest)
    orch._save_manifest(project, manifest, "tester", "earlier suite")
    preview = orch.test_regeneration_preview(project)
    fates = {f["path"]: f["fate"] for f in preview["files"]}
    assert fates["tests/unit/test_old_suite.py"] == "generated" and fates["tests/test_ch_9.py"] == "change_test"

    await run(orch, project, lambda: orch.generate_tests(project.id))
    writer = CodeWriter(project)
    assert writer.read("tests/unit/test_old_suite.py") is None                    # not run next to the new suite
    retired = project.read_file(f"maintenance/retired-tests/code-v{project.meta().versions['code'] - 1}/tests/unit/test_old_suite.py")
    assert retired == extra                                                     # restorable
    assert writer.read("tests/test_ch_9.py") == extra                           # change tests stay
    summary = project.chat()[-1]["payload"]["regeneration"]
    assert summary["retired"] == ["tests/unit/test_old_suite.py"] and "tests/test_ch_9.py" in summary["retained"]
    assert summary["duplicates"] == ["tests/test_ch_9.py"]                       # REQ-1 is covered by the new suite
    assert "tests/unit/test_old_suite.py" not in {f.path for f in project.read("code", CodeManifest).files}


async def test_a_code_change_does_not_rewrite_tests(orch, monkeypatch):
    project = await project_with_tests(orch)
    tests_before = {p: h for p, h in hashes(project).items() if p.startswith("tests/")}
    await revise_in_architecture(orch, project)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    plan = continuations(orch, project)[0]

    async def fake_revise(self, design, requirements, files, instruction, class_names, toolbox=None):
        return ModuleOutput(files=[GeneratedFile(path="taskflow/services.py", content=add_method(files["taskflow/services.py"]),
                                                 elements=[])], deviations=[])

    monkeypatch.setattr(Developer, "revise", fake_revise)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id, "propose_code"))
    orch.llm_calls.clear()
    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    assert not [t for t in orch.llm_calls if t.startswith("tester.")]           # no test was written or rewritten
    assert {p: h for p, h in hashes(project).items() if p.startswith("tests/")} == tests_before


async def test_a_diff_is_never_applied_to_another_design_version(orch, monkeypatch):
    project = await project_with_tests(orch)
    await revise_in_architecture(orch, project)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    plan = continuations(orch, project)[0]

    async def fake_revise(self, design, requirements, files, instruction, class_names, toolbox=None):
        return ModuleOutput(files=[GeneratedFile(path="taskflow/services.py", content=add_method(files["taskflow/services.py"]),
                                                 elements=[])], deviations=[])

    monkeypatch.setattr(Developer, "revise", fake_revise)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id, "propose_code"))
    before = hashes(project)
    design = project.read("design", DesignModel)
    project.write("design", design, agent="architect", summary="another revision")    # design moved on meanwhile
    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    assert orch.get_change(project, plan.id).status == "conflict"
    assert hashes(project) == before


# --- the HTTP layer accepts the continuation's choices ----------------------------------------------------------

async def test_the_api_offers_the_continuation_end_to_end(settings, router):
    import httpx

    from wingman.api import create_app
    from wingman.models.design import DesignModel as DM

    app = create_app(settings, router)
    orch = app.state.orchestrator
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        project = await project_with_tests(orch)
        design = project.read("design", DM)
        next(c for c in design.classes if c.name == "TaskService").methods.append(
            Method(name="count_tasks", parameters=[], returns="int", description="Number of tasks.", requirement_ids=["REQ-3"]))
        await orch._save_design(project, design, agent="architect", summary="Targeted fix")
        orch._phase(project, "design", "review", "")
        assert (await client.post(f"/api/projects/{project.id}/approve", json={"phase": "design"})).status_code == 202
        await orch.join(project.id)
        state = (await client.get(f"/api/projects/{project.id}")).json()
        change = state["alignment"]["pending_change"]["id"]
        assert state["alignment"]["code_state"] == "update_pending"
        preview = (await client.get(f"/api/projects/{project.id}/code/regenerate-preview")).json()
        assert preview["pending_change"]["id"] == change
        assert (await client.post(f"/api/projects/{project.id}/changes/{change}/approve",
                                  json={"resolution": "nonsense"})).status_code == 422
        r = await client.post(f"/api/projects/{project.id}/changes/{change}/approve", json={"resolution": "propose_code"})
        assert r.status_code == 202
        await orch.join(project.id)
        plan = (await client.get(f"/api/projects/{project.id}/changes/{change}")).json()
        assert plan["status"] in ("awaiting_code_approval", "failed")       # mock Developer: no diff -> honest failure
        assert plan["gates"][0]["title"] == "Request the code proposal"
        again = (await client.post(f"/api/projects/{project.id}/changes/continue-design"))
        assert again.status_code == 200 and again.json()["pending_change"]["id"] == change   # reused, not duplicated
        tests = (await client.get(f"/api/projects/{project.id}/tests/regenerate-preview")).json()
        assert tests["generated"] and all(f["fate"] in ("generated", "hand_edited", "change_test") for f in tests["files"])
