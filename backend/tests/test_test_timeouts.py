"""A test that never returns must not hide the results of the whole suite, and must reach the repair workflow.

Regression for the Tic-Tac-Toe benchmark (Gemini 3.1 Pro project): a generated test called `SessionCleanupTask.run()`,
a background loop that sleeps 30 minutes per iteration. The sandbox killed the whole run after 120 s and discarded its
output; there was no junit report, so the report had no test cases, the test was not named anywhere, two genuinely
failing tests stayed hidden, and "Fix failing tests with AI" stopped with "there are no results to repair".

Real: pytest subprocesses (local runner; the Docker sandbox where available), the runner plugin, progress log, failure
analysis. Mocked: the model (canned TaskFlow fixtures) and, in the lifecycle tests, the sandbox run itself.
"""

from __future__ import annotations

import shutil
import subprocess

import pytest

from wingman.models.code import RepairSession, TestCaseResult, TestReport
from wingman.repair_session import DIAGNOSABLE
from wingman.tools import failures, sandbox

from test_lifecycle import orch, project_with_tests  # noqa: F401
from test_workflow import run

SUITE = {
    "tests/__init__.py": "",
    "tests/test_a_quick.py": "def test_one():\n    assert 1 + 1 == 2\n\n\ndef test_two():\n    assert 'x' in 'xy'\n",
    "tests/test_b_loop.py": ("import time\n\nimport pytest\n\n\ndef worker():\n    while True:\n        time.sleep(1800)\n\n\n"
                             "@pytest.mark.requirement(\"REQ-12\")\ndef test_forever():\n    worker()\n"),
    "tests/test_c_wrong.py": "def test_after_the_loop():\n    assert 2 * 2 == 5\n",
}


def _write(root, files):
    for path, text in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


def _settings(settings):
    settings.allow_unsandboxed = True
    return settings


LOCAL = sandbox.RunnerStatus("local-unsandboxed", True, "")


# --- the whole run is killed: the finished tests keep their results, the running test is named ----------------------

async def test_a_killed_run_keeps_partial_results_and_names_the_running_test(tmp_path, settings, monkeypatch):
    monkeypatch.setattr(sandbox, "TEST_CASE_TIMEOUT_S", 0)          # only the run limit applies here
    _write(tmp_path, SUITE)
    raw = await sandbox.run_tests(LOCAL, _settings(settings), tmp_path, timeout=12)
    assert raw.timed_out and raw.junit == ""                       # killed: pytest never wrote its report
    cases = {c.id: c for c in sandbox.cases_from_progress(raw, SUITE)}
    assert cases["tests/test_a_quick.py::test_one"].outcome == "passed"
    assert cases["tests/test_a_quick.py::test_two"].outcome == "passed"
    hung = cases["tests/test_b_loop.py::test_forever"]
    assert hung.outcome == "error" and sandbox.RUN_TIMEOUT_MARK in hung.message
    assert hung.duration > 0 and hung.requirement_ids == ["REQ-12"]
    assert "tests/test_c_wrong.py::test_after_the_loop" not in cases  # never started: no result, never "passed"


async def test_the_output_written_before_the_kill_is_kept():
    code, out, timed_out = await sandbox._exec("python", "-c", "import time; print('reached', flush=True); time.sleep(60)",
                                               timeout=5)
    assert timed_out and code == -9 and "reached" in out


def test_progress_log_reports_failures_skips_and_setup_errors():
    raw = sandbox.RawRun(-9, "", "", 10.0, True, started_at=1000.0, progress=[
        {"event": "start", "nodeid": "tests/t.py::test_a", "t": 1000.5},
        {"event": "report", "nodeid": "tests/t.py::test_a", "when": "call", "outcome": "failed", "duration": 0.1,
         "longrepr": "tests/t.py:3: in test_a\nE   assert 1 == 2", "output": "printed"},
        {"event": "start", "nodeid": "tests/t.py::test_b", "t": 1001.0},
        {"event": "report", "nodeid": "tests/t.py::test_b", "when": "setup", "outcome": "skipped", "duration": 0.0, "longrepr": ""},
        {"event": "start", "nodeid": "tests/t.py::test_c", "t": 1001.2},
        {"event": "report", "nodeid": "tests/t.py::test_c", "when": "setup", "outcome": "failed", "duration": 0.0,
         "longrepr": "E   fixture 'db' not found"},
        {"event": "start", "nodeid": "tests/t.py::test_d", "t": 1002.0},
    ])
    cases = {c.name: c for c in sandbox.cases_from_progress(raw, {"tests/t.py": ""})}
    assert cases["test_a"].outcome == "failed" and "assert 1 == 2" in cases["test_a"].traceback
    assert cases["test_b"].outcome == "skipped" and cases["test_c"].outcome == "error"
    assert cases["test_d"].outcome == "error" and round(cases["test_d"].duration) == 8   # 1010 (killed) - 1002


# --- a timeout is a diagnosable failure, never a pass ----------------------------------------------------------------

def test_a_timed_out_test_is_a_diagnosable_failure_that_names_where_it_waited():
    tb = ("tests/unit/test_game.py:163: in test_session_cleanup_timeout\n    cleanup_task.run()\n"
          "tic_tac_toe_web_game/services.py:90: in run\n    time.sleep(1800)\n"
          "_wingman_runner.py:42: in expired\n    raise WingmanTestTimeout(...)\n"
          f"E   _wingman_runner.WingmanTestTimeout: {sandbox.TIMEOUT_MARK}: the test did not finish within 30s")
    case = TestCaseResult(id="tests/unit/test_game.py::test_session_cleanup_timeout", name="test_session_cleanup_timeout",
                          outcome="failed", duration=30.0, message=f"{sandbox.TIMEOUT_MARK}: did not finish", traceback=tb)
    report = TestReport(runner="docker", cases=[case, TestCaseResult(id="tests/t.py::test_ok", name="test_ok", outcome="passed")])
    assert not report.ok and report.counts["failed"] == 1
    group, = failures.analyse(report, {}).groups
    assert group.category in DIAGNOSABLE and group.action == "diagnose_code"
    assert group.title == "Did not finish in time: test_session_cleanup_timeout"
    assert "tic_tac_toe_web_game/services.py::run" in group.explanation        # not the runner plugin
    assert "meant to run forever" in group.explanation                        # neither side presumed wrong


# --- lifecycle: a killed run is reported as failed, with cases the repair workflow can use --------------------------

async def test_a_killed_run_is_a_failed_report_whose_tests_the_repair_session_can_work_on(orch, monkeypatch):  # noqa: F811
    project = await project_with_tests(orch)
    test_file = next(p for p in (project.dir / "app" / "tests").rglob("test_*.py"))
    rel = test_file.relative_to(project.dir / "app").as_posix()

    async def killed(*a, **k):
        return sandbox.RawRun(-9, "", "....", 120.0, True, started_at=1000.0, progress=[
            {"event": "start", "nodeid": f"{rel}::test_done", "t": 1001.0},
            {"event": "report", "nodeid": f"{rel}::test_done", "when": "call", "outcome": "passed", "duration": 0.01, "longrepr": ""},
            {"event": "start", "nodeid": f"{rel}::test_hangs", "t": 1002.0}])

    monkeypatch.setattr(sandbox, "run_tests", killed)
    await run(orch, project, lambda: orch.run_tests(project.id))
    report = project.read("testrun", TestReport)
    assert not report.ok and report.cases                                      # a timeout is never a pass
    assert "Timed out" in report.error and f"{rel}::test_hangs" in report.error
    assert {c.name: c.outcome for c in report.cases} == {"test_done": "passed", "test_hangs": "error"}
    groups = {g.key: g for g in failures.analyse(report, {}).groups}
    assert groups[f"timeout:{rel}::test_hangs"].category in DIAGNOSABLE        # the repair can start on it
    assert groups["run:timeout"].category == "infrastructure"                  # and the run-level cause stays visible

    await run(orch, project, lambda: orch.fix_failing_tests(project.id))
    assert not any("no results to repair" in m["text"] for m in project.chat()[-3:])
    session = project.read("repair_session", RepairSession)
    assert session is not None                                                 # the session started
    assert f"timeout:{rel}::test_hangs" in {g.key for g in session.groups}


# --- the Docker sandbox: the per-test limit stops the test, the rest of the suite runs -------------------------------

def _docker_ready() -> bool:
    if not shutil.which("docker"):
        return False
    return subprocess.run(["docker", "image", "inspect", "wingman-sandbox:1"], capture_output=True).returncode == 0


@pytest.mark.skipif(not _docker_ready(), reason="needs Docker and the wingman-sandbox:1 image")
async def test_the_per_test_limit_stops_a_never_ending_test_and_the_suite_completes(tmp_path, settings, monkeypatch):
    monkeypatch.setattr(sandbox, "TEST_CASE_TIMEOUT_S", 4)
    _write(tmp_path, SUITE)
    status = await sandbox.docker_status("wingman-sandbox:1")
    raw = await sandbox.run_tests(status, settings, tmp_path, timeout=90)
    assert not raw.timed_out and raw.junit                                    # the run completed and wrote its report
    cases = {c.name: c for c in sandbox.parse_junit(raw.junit, SUITE)}
    assert cases["test_forever"].outcome == "failed" and sandbox.TIMEOUT_MARK in cases["test_forever"].message
    assert "time.sleep(1800)" in cases["test_forever"].traceback               # where it was waiting
    assert cases["test_one"].outcome == cases["test_two"].outcome == "passed"
    assert cases["test_after_the_loop"].outcome == "failed"                    # a test after the loop is not hidden
