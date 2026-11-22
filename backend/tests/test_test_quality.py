"""Test-quality analysis (deterministic): criterion coverage, entry-point evidence, mutation reporting, and the
"close the verification gaps" change. Scenarios: a CLI app, a service with persistence, an HTTP API; plus a regression
check against the recorded artefacts of the first real (DeepSeek) Task Manager run.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from wingman.config import REPO_ROOT
from wingman.models.code import CodeFile, CodeManifest, TestCaseResult, TestReport
from wingman.models.design import DesignModel
from wingman.models.requirements import RequirementsDoc
from wingman.models.verification import Mutant, MutationReport
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools.plantuml import PlantUMLRenderer
from wingman.tools.pyast import criterion_markers
from wingman.tools.pyast import test_facts as read_test_facts
from wingman.tools.testquality import analyze, enclosing, env_vars

from test_lifecycle import project_with_tests
from test_workflow import run

CLI_MAIN = '''import os, sys
ENV = "TODO_DB"

def resolve() -> str:
    return os.environ.get(ENV) or "~/.todo.db"

def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    return 0 if args else 2

if __name__ == "__main__":
    raise SystemExit(main())
'''

UNIT_ONLY = '''import pytest
from todo_cli.services import TodoService

@pytest.mark.requirement("REQ-1")
def test_add_task_stores_it():
    assert TodoService
'''

PROCESS_TESTS = '''import subprocess, sys
import pytest

def run_cli(tmp_path, *args):
    env = {"TODO_DB": str(tmp_path / "t.db")}
    return subprocess.run([sys.executable, "-m", "todo_cli", *args], capture_output=True, text=True, env=env, timeout=20)

@pytest.mark.requirement("REQ-1")
@pytest.mark.criterion("REQ-1", 1)
def test_add_then_list_in_a_second_run(tmp_path):
    first = subprocess.run([sys.executable, "-m", "todo_cli", "add", "x"], capture_output=True, text=True)
    second = subprocess.run([sys.executable, "-m", "todo_cli", "list"], capture_output=True, text=True)
    assert first.returncode == 0 and "x" in second.stdout

@pytest.mark.requirement("REQ-2")
@pytest.mark.criterion("REQ-2", 2)
def test_unknown_command_fails(tmp_path):
    result = run_cli(tmp_path, "frobnicate")
    assert result.returncode != 0
    assert "help" in result.stderr
'''


def requirements_doc() -> RequirementsDoc:
    return RequirementsDoc.model_validate({
        "summary": "s", "user_roles": [], "assumptions": [], "out_of_scope": [],
        "requirements": [
            {"id": "REQ-1", "title": "Add task", "statement": "The system shall add a task and keep it after a restart.",
             "type": "functional", "priority": "must", "source": [],
             "acceptance_criteria": ["Given a title, when the user adds it, then it is listed in the next run.",
                                     "Given an empty title, when the user adds it, then an error is shown."]},
            {"id": "REQ-2", "title": "Help", "statement": "The system shall explain unknown commands.",
             "type": "functional", "priority": "should", "source": [],
             "acceptance_criteria": ["Given help, when it runs, then commands are listed.",
                                     "Given an unknown command, when it runs, then it exits non-zero and points to help."]},
        ]})


def cli_design(design: DesignModel) -> DesignModel:
    return design.model_copy(update={"system_name": "Todo CLI",
                                     "tech_stack": design.tech_stack.model_copy(update={"interface": "cli"})})


def manifest(paths: dict[str, str]) -> CodeManifest:
    return CodeManifest(files=[CodeFile(path=p, kind=k, sha256="x") for p, k in paths.items()],
                        entrypoint="todo_cli.__main__")


# --- AST facts --------------------------------------------------------------------------------------

def test_criterion_markers_and_test_facts_are_read_from_the_ast():
    assert criterion_markers(PROCESS_TESTS) == {"test_add_then_list_in_a_second_run": ["REQ-1#1"],
                                                "test_unknown_command_fails": ["REQ-2#2"]}
    facts = read_test_facts(PROCESS_TESTS)
    persistence = facts["test_add_then_list_in_a_second_run"]
    assert persistence.runs_process and persistence.runs_module == "todo_cli" and persistence.process_runs == 2
    assert persistence.checks_exit_code and persistence.checks_output
    failing = facts["test_unknown_command_fails"]                    # through the run_cli helper
    assert failing.runs_process and failing.expects_error and failing.checks_exit_code


def test_environment_variables_are_found_through_constants():
    assert env_vars({"todo_cli/__main__.py": CLI_MAIN, "tests/x.py": "os.getenv('IGNORED')"}) == ["TODO_DB"]


def test_enclosing_function_of_a_line():
    assert enclosing(CLI_MAIN, 5) == "resolve" and enclosing(CLI_MAIN, 9) == "main" and enclosing(CLI_MAIN, 1) == ""


# --- scenario A: CLI ----------------------------------------------------------------------------------

def test_cli_without_process_tests_reports_the_untested_entry_point(design):
    sources = {"todo_cli/__main__.py": CLI_MAIN, "tests/unit/test_service.py": UNIT_ONLY}
    q = analyze(requirements_doc(), cli_design(design), manifest({"todo_cli/__main__.py": "source", "tests/unit/test_service.py": "test"}),
                sources, None, 1)
    kinds = {g.kind for g in q.gaps}
    assert "entry_point_untested" in kinds and q.entry.run_command == "python -m todo_cli" and q.entry.env_vars == ["TODO_DB"]
    assert not q.entry.exercised
    assert {(c.requirement_id, c.index, c.status) for c in q.criteria} >= {("REQ-1", 2, "no_test")}


def test_cli_with_process_tests_counts_exit_codes_errors_and_persistence(design):
    sources = {"todo_cli/__main__.py": CLI_MAIN, "tests/integration/test_cli.py": PROCESS_TESTS}
    report = TestReport(runner="docker", ok=True, code_version=1, cases=[
        TestCaseResult(id="tests/integration/test_cli.py::test_add_then_list_in_a_second_run", name="a", outcome="passed"),
        TestCaseResult(id="tests/integration/test_cli.py::test_unknown_command_fails", name="b", outcome="failed")])
    q = analyze(requirements_doc(), cli_design(design),
                manifest({"todo_cli/__main__.py": "source", "tests/integration/test_cli.py": "test"}), sources, report, 1)
    assert q.entry.exercised and q.entry.exit_codes and q.entry.error_paths and q.entry.persistence_across_runs
    status = {(c.requirement_id, c.index): (c.status, c.mapping) for c in q.criteria}
    assert status[("REQ-1", 1)] == ("passed", "marker")
    assert status[("REQ-2", 2)] == ("failed", "marker")
    assert status[("REQ-1", 2)] == ("no_test", "none")
    assert {g.kind for g in q.gaps} >= {"criterion_failing", "criterion_untested"}
    assert "entry_point_untested" not in {g.kind for g in q.gaps}
    stale = analyze(requirements_doc(), cli_design(design), manifest({"todo_cli/__main__.py": "source", "tests/integration/test_cli.py": "test"}),
                    sources, report, 2)
    assert {c.status for c in stale.criteria if c.tests} == {"stale"}     # an old run never counts for new code


# --- scenario B: service with persistence, unmarked suite ------------------------------------------------

def test_unmarked_tests_are_mapped_by_wording_and_labelled_inferred(design):
    tests = '''import pytest
@pytest.mark.requirement("REQ-1")
def test_empty_title_shows_error():
    pass
'''
    sources = {"todo_cli/services.py": "class TodoService: pass", "tests/unit/test_s.py": tests}
    q = analyze(requirements_doc(), cli_design(design), manifest({"todo_cli/services.py": "source", "tests/unit/test_s.py": "test"}), sources, None, 1)
    crit = {(c.requirement_id, c.index): c for c in q.criteria}
    assert crit[("REQ-1", 2)].mapping == "inferred" and crit[("REQ-1", 2)].status == "not_run"
    assert crit[("REQ-1", 1)].mapping == "none"
    assert q.inferred == 1 and q.by_marker == 0


# --- scenario C: HTTP API (the TaskFlow fixture suite) ----------------------------------------------------

async def test_api_suite_exercises_the_app_through_an_http_client(settings, router):
    settings.allow_unsandboxed = True
    orch = Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router,
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))
    project = await project_with_tests(orch)
    q = orch.test_quality_of(project)
    assert q.entry.interface != "cli" and q.entry.exercised and q.entry.http_status and q.entry.error_paths
    assert "TASKFLOW_DB" in q.entry.env_vars


# --- mutation reporting --------------------------------------------------------------------------------------

def test_equivalent_survivors_are_excluded_from_the_score_and_invalid_ones_never_count():
    report = MutationReport(mutants=[Mutant(id="M1", file="a.py", line=1, operator="x", original="a", mutated="b", outcome="killed"),
                                     Mutant(id="M2", file="a.py", line=2, operator="x", original="a", mutated="b", outcome="survived"),
                                     Mutant(id="M3", file="a.py", line=3, operator="x", original="a", mutated="b", outcome="survived",
                                            verdict="equivalent", verdict_reason="spec only says non-zero"),
                                     Mutant(id="M4", file="a.py", line=4, operator="x", original="a", mutated="b", outcome="invalid")])
    assert (report.killed, report.survived, report.equivalent) == (1, 1, 1) and report.score == 0.5


# --- the "close the gaps" change -----------------------------------------------------------------------------

async def test_test_improvement_change_adds_reviewed_tests_and_remeasures(settings, router):
    settings.allow_unsandboxed = True
    orch = Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router,
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))
    project = await project_with_tests(orch)
    plan = orch.create_change(project.id, "tests", "Close the verification gaps.")
    await orch.join(project.id)
    plan = orch.get_change(project, plan.id)
    assert plan.status == "awaiting_code_approval"
    assert [c.path for c in plan.code_changes] == ["tests/integration/test_ch_1.py"] and plan.code_changes[0].new_file
    assert any(s.actor == "tool:test-quality" for s in plan.steps)
    assert not (project.dir / "app" / "tests" / "integration" / "test_ch_1.py").exists()     # nothing written yet

    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    plan = orch.get_change(project, plan.id)
    assert plan.status == "completed" and plan.verification.tests_ran and plan.verification.failed == 0
    assert any(s.actor == "tool:mutation" for s in plan.steps)                                 # strength re-measured
    q = orch.test_quality_of(project)
    assert next(c for c in q.criteria if c.requirement_id == "REQ-1" and c.index == 1).mapping == "marker"


# --- regression: the gaps of the first real run are found -------------------------------------------------------

REAL = REPO_ROOT / "showcases" / "runs" / "01-task-manager-real"


@pytest.mark.skipif(not REAL.exists(), reason="recorded real showcase artefacts are not present")
def test_the_recorded_real_task_manager_suite_shows_its_entry_point_gap():
    read = lambda p, m: m.model_validate_json((REAL / p).read_text(encoding="utf-8"))  # noqa: E731
    requirements = read("docs/requirements.json", RequirementsDoc)
    design = read("design/model.json", DesignModel)
    code = read("code/manifest.json", CodeManifest)
    sources = {f.path: (REAL / "app" / f.path).read_text(encoding="utf-8") for f in code.files if (REAL / "app" / f.path).exists()}
    q = analyze(requirements, design, code, sources, None, 0)
    assert not q.entry.exercised                       # tests built the controller directly, never ran the program
    assert q.entry.run_command == "python -m wingman_task_cli" and "WINGMAN_TASKS_DB" in q.entry.env_vars
    kinds = {g.kind for g in q.gaps}
    assert "entry_point_untested" in kinds
    assert q.by_marker == 0                            # the suite predates criterion markers: mapping is only inferred
    _ = json  # keep the import list stable for readers
