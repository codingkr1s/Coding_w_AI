"""Regression tests for the workflow audit findings B1-B10 (docs/WORKFLOW_AUDIT_FIXES.md). Mock LLM only; agent steps
that the mock cannot produce meaningfully (a code diff, a targeted test file) use deterministic fakes."""

from __future__ import annotations

import ast
import json
import shlex

import pytest

from wingman import runtime as rt
from wingman.agents.developer import Developer
from wingman.agents.tester import Tester
from wingman.changes import ChangeError
from wingman.models.code import (
    CodeManifest, DeployReport, GeneratedFile, ModuleOutput, Proposal, TestCaseResult, TestFile, TestReport, TestSuite,
)
from wingman.models.requirements import RequirementsDoc
from wingman.tools import failures, smoke
from wingman.tools.codewriter import CodeWriter

from test_lifecycle import project_with_tests
from test_workflow import run
from test_workflow_reliability import add_method, continuations, hashes, orch, revise_in_architecture  # noqa: F401


async def fake_revise(self, design, requirements, files, instruction, class_names, toolbox=None):
    path = "taskflow/services.py"
    return ModuleOutput(files=[GeneratedFile(path=path, content=add_method(files[path]), elements=[])], deviations=[])


NEW_TEST = 'import pytest\n\n\n@pytest.mark.requirement("REQ-11")\ndef test_count_tasks_is_reported():\n    assert True\n'


async def fake_tests_for(self, design, requirements, entry, target_ids, module_path):
    return TestSuite(files=[TestFile(path=module_path, content=NEW_TEST)], notes="fake")


def add_requirement(orch, project, rid="REQ-11", title="Count tasks"):
    doc = project.read("requirements", RequirementsDoc)
    new = doc.requirements[0].model_copy(update={"id": rid, "title": title,
                                                 "statement": f"The system shall {title.lower()}."})
    orch.edit_requirements(project.id, doc.model_copy(update={"requirements": [*doc.requirements, new]}))


async def approve_requirements_and_design(orch, project):
    await run(orch, project, lambda: orch.approve(project.id, "requirements"))
    await run(orch, project, lambda: orch.approve(project.id, "design", "test fixture: reviewed"))


# --- B1: requirements changed in P1 carry their test obligations into the code update ---------------------------

async def test_b1_new_requirement_from_p1_becomes_a_test_obligation(orch):
    project = await project_with_tests(orch)
    tests_before = {p: h for p, h in hashes(project).items() if p.startswith("tests/")}
    add_requirement(orch, project)
    await approve_requirements_and_design(orch, project)
    plans = continuations(orch, project)
    assert len(plans) == 1
    plan = plans[0]
    assert plan.requirements_diff["added"] == ["REQ-11"]
    assert plan.tests_to_write == ["REQ-11"]
    assert any("REQ-11" in r for r in plan.risks)
    assert {p: h for p, h in hashes(project).items() if p.startswith("tests/")} == tests_before   # nothing written yet


async def test_b1_several_requirement_revisions_use_the_codes_baseline(orch):
    project = await project_with_tests(orch)
    baseline = project.read("code", CodeManifest).requirements_version
    add_requirement(orch, project, "REQ-11", "Count tasks")
    add_requirement(orch, project, "REQ-12", "Export tasks")         # a second revision before the design approval
    await approve_requirements_and_design(orch, project)
    plan = continuations(orch, project)[0]
    assert sorted(plan.requirements_diff["added"]) == ["REQ-11", "REQ-12"]
    assert sorted(plan.tests_to_write) == ["REQ-11", "REQ-12"]
    assert any(s.action.startswith(f"Compared requirements v") and f"v{baseline}" in s.action for s in plan.steps)


async def test_b1_changed_and_removed_requirements_are_reported_not_rewritten(orch):
    project = await project_with_tests(orch)
    doc = project.read("requirements", RequirementsDoc)
    first = doc.requirements[0]
    changed = first.model_copy(update={"acceptance_criteria": [*first.acceptance_criteria, "Given x, when y, then z."]})
    orch.edit_requirements(project.id, doc.model_copy(update={"requirements": [changed, *doc.requirements[1:-1]]}))
    await approve_requirements_and_design(orch, project)
    plan = continuations(orch, project)[0]
    assert plan.requirements_diff["changed"] == [first.id]
    assert plan.requirements_diff["removed"] == [doc.requirements[-1].id]
    assert plan.tests_to_write == []
    assert any("Changed requirements" in r for r in plan.risks) and any("Removed requirements" in r for r in plan.risks)


async def test_b1_the_code_gate_writes_tests_only_for_the_new_requirement(orch, monkeypatch):
    project = await project_with_tests(orch)
    tests_before = {p: h for p, h in hashes(project).items() if p.startswith("tests/")}
    add_requirement(orch, project)
    await approve_requirements_and_design(orch, project)
    plan = continuations(orch, project)[0]
    monkeypatch.setattr(Developer, "revise", fake_revise)
    monkeypatch.setattr(Tester, "write_tests_for", fake_tests_for)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id, "propose_code"))
    plan = orch.get_change(project, plan.id)
    assert plan.status == "awaiting_code_approval"
    assert "REQ-11" in orch.change_extras(project, plan)["gates"][1]["writes"]
    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    after = {p: h for p, h in hashes(project).items() if p.startswith("tests/")}
    new_files = sorted(set(after) - set(tests_before))
    assert new_files == [f"tests/test_{plan.id.lower().replace('-', '_')}.py"]       # one new file, nothing rewritten
    assert all(after[p] == h for p, h in tests_before.items())
    manifest = project.read("code", CodeManifest)
    assert manifest.requirements_version == project.meta().approved_versions["requirements"]


async def test_b1_a_test_fix_does_not_move_the_codes_design_baseline(orch):
    project = await project_with_tests(orch)
    await revise_in_architecture(orch, project)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    built_from = project.read("code", CodeManifest).design_version
    test_path = next(p for p in hashes(project) if p.startswith("tests/") and p.endswith(".py") and "conftest" not in p
                     and not p.endswith("__init__.py"))
    content = CodeWriter(project).read(test_path) + "\n# clarified\n"
    project.write("proposal", Proposal(id="p1", kind="test_fix", summary="clarify a test", files={test_path: content}),
                  agent="tester", summary="fix")
    await run(orch, project, lambda: orch.apply_proposal(project.id))
    assert project.read("code", CodeManifest).design_version == built_from           # still behind the approved design
    assert orch.alignment_of(project)["code_state"] == "update_pending"


# --- B2: a direct Maintenance reconciliation resolves the matching continuation ---------------------------------

async def test_b2_direct_reconciliation_closes_the_satisfied_continuation(orch, monkeypatch):
    project = await project_with_tests(orch)
    await revise_in_architecture(orch, project)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    cont = continuations(orch, project)[0]
    other = orch.create_change(project.id, "requirement", "Tasks should also have a priority (low, medium, high).")
    await orch.join(project.id)
    monkeypatch.setattr(Developer, "revise", fake_revise)
    await run(orch, project, lambda: orch.reconcile(project.id, "design_to_code"))
    await run(orch, project, lambda: orch.apply_proposal(project.id))
    closed = orch.get_change(project, cont.id)
    assert closed.status == "rejected" and closed.steps[-1].action == "Superseded"
    assert "Maintenance" in closed.steps[-1].detail
    assert orch.alignment_of(project)["pending_change"] is None
    assert orch.alignment_of(project)["code_state"] == "current"
    assert orch.get_change(project, other.id).status == "awaiting_approval"          # unrelated plan stays open


async def test_b2_partial_reconciliation_keeps_the_update_open(orch, monkeypatch):
    project = await project_with_tests(orch)
    await revise_in_architecture(orch, project)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    cont = continuations(orch, project)[0]

    async def partial(self, design, requirements, files, instruction, class_names, toolbox=None):
        path = "taskflow/services.py"
        return ModuleOutput(files=[GeneratedFile(path=path, content=add_method(files[path], "something_else"),
                                                 elements=[])], deviations=[])

    monkeypatch.setattr(Developer, "revise", partial)
    await run(orch, project, lambda: orch.reconcile(project.id, "design_to_code"))
    await run(orch, project, lambda: orch.apply_proposal(project.id))
    still = orch.get_change(project, cont.id)
    assert still.status == "awaiting_approval" and still.steps[-1].action == "Partly resolved elsewhere"
    assert orch.alignment_of(project)["code_state"] == "update_pending"              # not claimed current


# --- B3: restore re-establishes the design/code relation ---------------------------------------------------------

async def apply_design_change(orch, project, monkeypatch):
    monkeypatch.setattr(Developer, "revise", fake_revise)
    plan = orch.create_change(project.id, "design", "Add a method count_tasks() -> int to TaskService.")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    return orch.get_change(project, plan.id)


async def test_b3_restore_leaves_no_false_code_update(orch, monkeypatch):
    project = await project_with_tests(orch)
    before = hashes(project)
    plan = await apply_design_change(orch, project, monkeypatch)
    calls = len(orch.llm_calls)
    await run(orch, project, lambda: orch.restore_change(project.id, plan.id))
    assert orch.get_change(project, plan.id).status == "restored"
    manifest = project.read("code", CodeManifest)
    meta = project.meta()
    assert manifest.design_version == meta.approved_versions["design"]               # same content, current number
    alignment = orch.alignment_of(project)
    assert alignment["code_state"] == "current" and alignment["pending_change"] is None
    assert continuations(orch, project) == []
    assert len(orch.llm_calls) == calls                                              # no AI call
    assert {p: h for p, h in hashes(project).items() if not p.startswith("tests/test_ch")} == \
        {p: h for p, h in before.items()}
    assert any(e["kind"] == "restore" for e in project._read_jsonl("changes.jsonl"))   # history kept


async def test_b3_restore_refuses_to_overwrite_newer_work(orch, monkeypatch):
    project = await project_with_tests(orch)
    plan = await apply_design_change(orch, project, monkeypatch)
    edited = CodeWriter(project).read("taskflow/services.py") + "\n# newer work\n"
    orch.save_code_file(project.id, "taskflow/services.py", edited)
    with pytest.raises(ChangeError, match="changed after"):
        orch.restore_change(project.id, plan.id)
    assert CodeWriter(project).read("taskflow/services.py") == edited


# --- B4: the design-review state is exposed for the Code page -------------------------------------------------

async def test_b4_alignment_reports_a_design_waiting_for_approval(orch):
    project = await project_with_tests(orch)
    await revise_in_architecture(orch, project)
    alignment = orch.alignment_of(project)
    assert alignment["design_in_review"] is True and alignment["code_state"] == "current"
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    alignment = orch.alignment_of(project)
    assert alignment["design_in_review"] is False and alignment["code_state"] == "update_pending"


# --- B5: a stale gate-2 diff is superseded visibly ------------------------------------------------------------

async def test_b5_a_newer_approved_design_supersedes_a_pending_diff(orch, monkeypatch):
    project = await project_with_tests(orch)
    monkeypatch.setattr(Developer, "revise", fake_revise)
    old = orch.create_change(project.id, "design", "Add a method count_tasks() -> int to TaskService.")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change(project.id, old.id))
    assert orch.get_change(project, old.id).status == "awaiting_code_approval"
    before = hashes(project)
    await revise_in_architecture(orch, project, "count_open")
    await run(orch, project, lambda: orch.approve(project.id, "design", "test fixture: reviewed"))
    stale = orch.get_change(project, old.id)
    current = continuations(orch, project)[0]
    assert stale.status == "conflict" and stale.steps[-1].action == f"Superseded by {current.id}"
    assert current.id in stale.error
    assert stale.code_changes                                                        # the reviewed diff is kept
    assert orch.pending_code_update(project)["id"] == current.id
    with pytest.raises(ChangeError):
        orch.approve_change_code(project.id, old.id)                                 # cannot overwrite
    assert hashes(project) == before


# --- B6: command discovery from common argparse layouts -------------------------------------------------------

SBM_TOP = """usage: reserve [-h] [--db PATH] entity ...

Manage sports facility reservations.

positional arguments:
  entity
    customer  Manage customers.
    court     Manage courts.
    booking   Manage bookings.

options:
  -h, --help  show this help message and exit
  --db PATH   Path to the SQLite database file (default: reservations.db).
"""

SBM_COURT = """usage: reserve court [-h] action ...

positional arguments:
  action
    add         Register a court.
    deactivate  Deactivate a court.
    list        List courts.

options:
  -h, --help    show this help message and exit
"""


def test_b6_metavar_subparsers_are_recognised():
    assert rt.help_subcommands(SBM_TOP) == ["customer", "court", "booking"]
    assert rt.help_subcommands(SBM_COURT) == ["add", "deactivate", "list"]


def test_b6_other_layouts_and_safety():
    assert rt.help_subcommands("usage: notes [-h] {note,tag} ...\n") == ["note", "tag"]
    assert rt.help_subcommands("usage: x [-h] {ok,$(evil)} ...") == []
    plain = "usage: greet [-h] name\n\npositional arguments:\n  name        The name to greet\n\noptions:\n  -h, --help  show\n"
    assert rt.help_subcommands(plain) == []                         # an ordinary argument is not a subcommand
    titled = "usage: tool [-h] {run,stop} ...\n\ncommands:\n  {run,stop}\n    run   Run it.\n    stop  Stop it.\n"
    assert rt.help_subcommands(titled) == ["run", "stop"]
    hostile = "usage: x [-h] cmd ...\n\npositional arguments:\n  cmd\n    ok        Fine.\n    rm;-rf    Bad.\n"
    assert rt.help_subcommands(hostile) == ["ok"]
    options_only = "usage: x [-h]\n\noptions:\n  -h, --help\n    show this help\n"
    assert rt.help_subcommands(options_only) == []


# --- B7: the dominant shared cause leads ---------------------------------------------------------------------------

CRASH = ("AssertionError: assert 1 == 0\n +  where 1 = CompletedProcess(args=['python', '-m', 'reserve'], "
         "stderr='...\\nTypeError: CliController.__init__() takes from 1 to 2 positional arguments but 4 were given\\n').returncode")


def _case(i, message, tb):
    return TestCaseResult(id=f"tests/t.py::test_{i}", name=f"test_{i}", outcome="failed", message=message, traceback=tb)


def test_b7_a_shared_crash_outranks_an_isolated_environment_error():
    cases = [_case(i, CRASH, f"tests/t.py:{i}: in test_{i}\nE   {CRASH}") for i in range(84)]
    cases += [_case(100 + i, "AssertionError: \nassert None", "tests/t.py:3: in t\nE   AssertionError: \nE   assert None")
              for i in range(8)]
    cases += [_case(200, "sqlite3.OperationalError: no such table: courts",
                    "tests/t.py:9: in t\nE   sqlite3.OperationalError: no such table: courts")]
    analysis = failures.analyse(TestReport(runner="docker", cases=cases), ["reserve/__main__.py"])
    first = analysis.groups[0]
    assert first.key.startswith("app-crash:") and len(first.test_ids) == 84 and first.action == "diagnose_code"
    assert "one application crash explains 84 of them" in analysis.headline
    assert any(g.category == "environment" for g in analysis.groups)             # still visible


def test_b7_a_real_environment_blocker_still_leads():
    missing = ("ModuleNotFoundError: No module named 'fastapi'",
               "tests/t.py:1: in <module>\nE   ModuleNotFoundError: No module named 'fastapi'")
    cases = [_case(i, *missing) for i in range(40)] + [_case(100 + i, CRASH, f"E   {CRASH}") for i in range(3)]
    analysis = failures.analyse(TestReport(runner="docker", cases=cases), ["reserve/__main__.py"])
    assert analysis.groups[0].category == "environment" and len(analysis.groups[0].test_ids) == 40
    stopped = failures.analyse(TestReport(runner="docker", cases=[_case(i, CRASH, f"E   {CRASH}") for i in range(5)],
                                          error="Timed out after 120s and was killed."), ["reserve/__main__.py"])
    assert stopped.groups[0].key == "run:timeout"                               # the stopped run itself comes first


# --- B8: approving the deployment configuration is not a verified deployment -----------------------------------

async def deploy_project(orch):
    project = await project_with_tests(orch)
    await run(orch, project, lambda: orch.approve(project.id, "tests"))
    await run(orch, project, lambda: orch.generate_deploy(project.id))
    return project


async def test_b8_approval_without_a_container_start_is_not_verified(orch):
    project = await deploy_project(orch)
    report = project.read("deploy", DeployReport)
    report.verified = False
    project.put("deploy", report)
    await run(orch, project, lambda: orch.approve(project.id, "deploy"))
    phase = project.meta().phases["deploy"]
    assert phase.status == "approved" and "NOT verified" in phase.note
    assert orch.deploy_status(project)["verified"] is False
    assert orch.alignment_of(project)["deployment"]["verified"] is False
    assert orch.alignment_of(project)["deployment"]["approved"] is True
    assert "not verified" in project.chat()[-1]["text"]


async def test_b8_docker_unavailable_and_failed_start_stay_unverified(orch):
    from wingman.models.code import DeployCheck
    project = await deploy_project(orch)
    report = project.read("deploy", DeployReport)
    report.validated, report.verified, report.raw = True, False, {}
    report.code_version = project.meta().versions["code"]
    report.checks = [DeployCheck(name="docker build", status="unavailable", detail="no docker")]
    project.put("deploy", report)
    status = orch.deploy_status(project)
    assert status["stage"] == "unavailable" and status["verified"] is False
    report.checks = [DeployCheck(name="docker build", status="passed"),
                     DeployCheck(name="container starts and answers", status="failed")]
    project.put("deploy", report)
    status = orch.deploy_status(project)
    assert status["stage"] == "failed" and status["verified"] is False


async def test_b8_a_verified_container_start_is_verified(orch):
    project = await deploy_project(orch)
    report = project.read("deploy", DeployReport)
    report.validated, report.verified, report.raw = True, True, {}
    report.code_version = project.meta().versions["code"]
    project.put("deploy", report)
    await run(orch, project, lambda: orch.approve(project.id, "deploy"))
    assert orch.deploy_status(project)["verified"] is True
    assert "verified for the current code" in project.meta().phases["deploy"].note


# --- B10: the displayed smoke command is the command that runs, as valid text ---------------------------------

def test_b10_displayed_asgi_command_is_valid_python():
    kind, argv = smoke.target_of("taskflow.main:app", [])
    shown = smoke.display_command(kind, argv)
    args = shlex.split(shown)
    assert args[:2] == ["python", "-c"] and args[2:] == argv[1:]                 # exactly what runs
    tree = ast.parse(args[2])
    assert "taskflow.main" in args[2] and '"app"' in args[2] and tree.body
    assert smoke.display_command(*smoke.target_of("reserve", ["reserve/__main__.py"])) == "python -m reserve --help"
    assert smoke.display_command("unsupported", []) == ""
    assert json.dumps(shown)                                                     # plain text, nothing executable added
