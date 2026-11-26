"""Mutation outcomes rest on execution evidence: only a test that ran and failed is a detection. Timeouts, runner and
collection errors and inconclusive runs are reported separately and never count as detected (score, headline, API).

The sandbox is replaced by scripted runs here (exit code, timeout flag, JUnit XML), so every outcome is deterministic;
test_verification.py keeps the real end-to-end run."""

from __future__ import annotations

import asyncio
import sys

import pytest

from wingman.models.verification import Mutant, MutationReport
from wingman.tools import sandbox
from wingman.tools.mutation import classify_run
from wingman.models.code import TestCaseResult
from wingman.outcomes import _other as outcome_of
from wingman.tools.sandbox import RawRun, RunnerStatus

from test_api import client  # noqa: F401
from test_lifecycle import orch, project_with_tests  # noqa: F401
from test_workflow import run


def case(outcome, message="", id="tests/test_services.py::test_add"):
    return TestCaseResult(id=id, name=id.split("::")[-1], outcome=outcome, message=message)


def junit(*cases):
    body = ""
    for c in cases:
        inner = {"failed": '<failure message="AssertionError: assert 1 == 2">x</failure>',
                 "error": '<error message="failed on setup with &quot;ValueError&quot;">x</error>',
                 "collection": '<error message="collection failure">ImportError: boom</error>',
                 "skipped": '<skipped message="skip"/>', "passed": ""}[c]
        classname = "" if c == "collection" else "tests.test_services"
        body += f'<testcase classname="{classname}" name="test_{len(body)}" time="0.01">{inner}</testcase>'
    return f'<?xml version="1.0"?><testsuites><testsuite>{body}</testsuite></testsuites>'


# --- 1-5, 7: the classification itself ----------------------------------------------------------------------------

def test_1_a_failing_assertion_is_a_kill():
    outcome, evidence, detail, detecting = classify_run(1, False, [case("passed"), case("failed", "AssertionError: assert 1 == 2")], 60)
    assert (outcome, evidence) == ("killed", "test_failure") and "assertion failed" in detail and len(detecting) == 1


def test_1b_a_test_erroring_against_the_mutant_is_a_kill_with_its_own_evidence():
    outcome, evidence, _, _ = classify_run(1, False, [case("error", "failed on setup with ValueError")], 60)
    assert (outcome, evidence) == ("killed", "test_error")


def test_2_all_tests_passing_is_a_survivor():
    outcome, evidence, detail, _ = classify_run(0, False, [case("passed"), case("passed", id="t::b")], 60)
    assert (outcome, evidence) == ("survived", "tests_passed") and "All 2 tests" in detail


def test_3_a_timeout_is_not_a_kill():
    outcome, evidence, detail, _ = classify_run(-9, True, [], 60)
    assert (outcome, evidence) == ("timeout", "timeout")
    assert detail == "Execution exceeded 60 seconds. Test detection could not be confirmed."
    assert "caught" not in detail


@pytest.mark.parametrize("code,word", [(125, "Docker could not start"), (137, "killed"), (3, "internal error"),
                                       (4, "called incorrectly"), (5, "no tests were collected")])
def test_4_runner_and_container_failures_are_errors(code, word):
    outcome, evidence, detail, _ = classify_run(code, False, [case("failed")], 60)   # even with a stray failure
    assert (outcome, evidence) == ("error", "runner") and word.lower() in detail.lower()


def test_5_a_collection_failure_is_an_error_not_a_kill():
    collect = case("error", "collection failure", id="tests.test_services")
    assert classify_run(2, False, [collect], 60)[:2] == ("error", "collection")
    assert classify_run(2, False, [], 60)[:2] == ("error", "collection")       # interrupted before any test ran
    # the old rule ("exit != 0" -> killed, "the tests could not even import the mutated code") is gone
    assert classify_run(1, False, [], 60)[0] == "inconclusive"


def test_7_no_evidence_is_inconclusive_never_a_survivor():
    assert classify_run(0, False, [], 60)[:2] == ("inconclusive", "no_results")
    assert classify_run(0, False, [case("skipped")], 60)[:2] == ("inconclusive", "no_results")


# --- 3, 7, 8: score and headline -----------------------------------------------------------------------------------

def mutant(i, outcome, verdict=""):
    return Mutant(id=f"M{i}", file="a.py", line=i, operator="comparison", original="a", mutated="b", outcome=outcome,
                  evidence="x", verdict=verdict)


def test_3_reproduces_the_reported_bug_ten_timeouts_are_not_ten_of_ten_caught():
    report = MutationReport(mutants=[mutant(i, "timeout") for i in range(10)], candidates=303, sampled=10)
    assert report.killed == 0 and report.score is None                       # was: killed 10, score 100 %
    assert "0 of 10 attempted" in report.headline() and "10 timed out" in report.headline()


def test_7_nothing_evaluated_has_no_score():
    report = MutationReport(mutants=[mutant(1, "error"), mutant(2, "inconclusive"), mutant(3, "invalid")], sampled=3)
    s = report.summary()
    assert s["score"] is None and s["evaluated"] == 0 and s["attempted"] == 2 and s["invalid"] == 1


def test_8_mixed_outcomes_score_only_killed_against_survived():
    outcomes = ["killed"] * 6 + ["survived"] * 2 + ["timeout", "error", "inconclusive", "invalid"]
    report = MutationReport(mutants=[mutant(i, o) for i, o in enumerate(outcomes)] + [mutant(99, "survived", "equivalent")],
                            sampled=13, candidates=303)
    s = report.summary()
    assert (s["killed"], s["survived"], s["equivalent"], s["timeouts"], s["errors"], s["inconclusive"], s["invalid"]) == \
        (6, 2, 1, 1, 1, 1, 1)
    assert s["evaluated"] == 8 and s["attempted"] == 12 and s["unresolved"] == 3
    assert s["score"] == 0.75                                                # 6 / (6 + 2)
    assert "not counted as detected" in report.headline()


def test_old_stored_reports_are_shown_honestly():
    old = MutationReport.model_validate({"mutants": [
        {"id": "M1", "file": "a.py", "line": 1, "operator": "x", "original": "a", "mutated": "b", "outcome": "timeout",
         "detail": "killed after 60s (counts as caught)"},
        {"id": "M2", "file": "a.py", "line": 2, "operator": "x", "original": "a", "mutated": "b", "outcome": "killed",
         "detail": "the tests could not even import the mutated code"},
        {"id": "M3", "file": "a.py", "line": 3, "operator": "x", "original": "a", "mutated": "b", "outcome": "killed",
         "killed_by": ["t::x"]}]})
    assert [m.outcome for m in old.mutants] == ["timeout", "error", "killed"]
    assert "counts as caught" not in old.mutants[0].detail and old.killed == 1 and old.sampled == 0
    assert old.summary()["sampled"] == 3 and old.complete


# --- full runs with a scripted sandbox -----------------------------------------------------------------------------

def scripted(monkeypatch, runs):
    """Replace the sandbox: each mutant gets the next scripted RawRun (or exception)."""
    async def select_runner(settings):
        return RunnerStatus("local-unsandboxed", True, "scripted")

    queue = list(runs)

    async def run_tests(status, settings, work, timeout=None, extra_args=(), image=None):
        item = queue.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    monkeypatch.setattr(sandbox, "select_runner", select_runner)
    monkeypatch.setattr(sandbox, "run_tests", run_tests)


async def test_8_a_full_run_with_mixed_evidence(orch, monkeypatch):
    project = await project_with_tests(orch)
    scripted(monkeypatch, [RawRun(1, junit("passed", "failed"), "", 1), RawRun(0, junit("passed", "passed"), "", 1),
                           RawRun(-9, "", "", 60, True), RawRun(125, "", "", 0), RuntimeError("docker socket gone"),
                           RawRun(2, junit("collection"), "", 1), RawRun(0, "", "", 1)])
    await run(orch, project, lambda: orch.run_mutation(project.id, 7))
    report = project.read("mutation", MutationReport)
    assert [m.outcome for m in report.mutants] == ["killed", "survived", "timeout", "error", "error", "error", "inconclusive"]
    assert [m.evidence for m in report.mutants] == ["test_failure", "tests_passed", "timeout", "runner", "runner",
                                                    "collection", "no_results"]
    assert report.mutants[0].killed_by and report.mutants[0].exit_code == 1 and report.mutants[0].tests_run == 2
    assert report.mutants[2].exit_code is None
    assert report.score == 0.5 and report.complete and report.sampled == 7
    chat = project.chat()[-1]["text"]
    assert "1 of 7 attempted mutants were detected" in chat and "not overall correctness" in chat


async def test_6_an_interrupted_run_keeps_its_partial_result(orch, monkeypatch):
    project = await project_with_tests(orch)
    scripted(monkeypatch, [])
    queue_runs = [RawRun(1, junit("failed"), "", 1), RawRun(0, junit("passed"), "", 1)]

    async def run_tests(status, settings, work, timeout=None, extra_args=(), image=None):
        if not queue_runs:
            raise asyncio.CancelledError()
        return queue_runs.pop(0)

    monkeypatch.setattr(sandbox, "run_tests", run_tests)
    with pytest.raises(asyncio.CancelledError):
        await orch._run_mutation(project, 5)
    report = project.read("mutation", MutationReport)
    assert not report.complete and report.interrupted == "cancelled" and report.sampled == 5
    assert [m.outcome for m in report.mutants] == ["killed", "survived"]
    assert "Partial run: 2 of 5" in report.headline()
    assert outcome_of(project, "mutation")["ok"] is False


async def test_6b_a_run_that_dies_is_visible_as_incomplete(orch, monkeypatch):
    project = await project_with_tests(orch)
    scripted(monkeypatch, [RawRun(1, junit("failed"), "", 1)])
    original = project.amend
    on_disk = []

    def die(name, value):
        original(name, value)
        on_disk.append(project.read("mutation", MutationReport))   # what a process killed right now leaves behind
        raise KeyboardInterrupt

    monkeypatch.setattr(project, "amend", die)
    with pytest.raises(KeyboardInterrupt):
        await orch._run_mutation(project, 3)
    assert not on_disk[0].complete and len(on_disk[0].mutants) == 1 and on_disk[0].sampled == 3


async def test_7_only_unresolved_results_are_never_reported_as_good(orch, monkeypatch):
    project = await project_with_tests(orch)
    scripted(monkeypatch, [RawRun(-9, "", "", 60, True)] * 3)
    await run(orch, project, lambda: orch.run_mutation(project.id, 3))
    result = outcome_of(project, "mutation")
    assert result["ok"] is False and "0 of 3 attempted" in result["text"] and "3 timed out" in result["text"]


# --- 9: what the API hands the frontend ------------------------------------------------------------------------

async def test_9_the_verification_api_exposes_every_category(orch, monkeypatch):
    project = await project_with_tests(orch)
    scripted(monkeypatch, [RawRun(1, junit("failed"), "", 1), RawRun(-9, "", "", 60, True), RawRun(0, "", "", 1)])
    await run(orch, project, lambda: orch.run_mutation(project.id, 3))
    m = orch.verification_of(project)["mutation"]
    for key in ("killed", "survived", "timeouts", "errors", "inconclusive", "invalid", "evaluated", "attempted",
                "sampled", "candidates", "complete", "score", "formula", "headline"):
        assert key in m, key
    assert (m["killed"], m["timeouts"], m["inconclusive"], m["evaluated"], m["attempted"]) == (1, 1, 1, 1, 3)
    assert m["score"] == 1.0 and "not counted as detected" in m["headline"]
    assert {x["outcome"] for x in m["mutants"]} == {"killed", "timeout", "inconclusive"}
    assert all(x["evidence"] and x["detail"] for x in m["mutants"])
    evidence = orch.evidence_of(project)["mutation"]
    assert evidence["timeouts"] == 1 and evidence["evaluated"] == 1 and evidence["sampled"] == 3


# --- 5 (cleanup): a cancelled run leaves no process behind -------------------------------------------------------

async def test_a_cancelled_test_process_is_killed():
    started = {}
    original = asyncio.create_subprocess_exec

    async def spy(*args, **kwargs):
        proc = await original(*args, **kwargs)
        started["proc"] = proc
        return proc

    asyncio_mod = sandbox.asyncio
    task = None
    try:
        asyncio_mod.create_subprocess_exec = spy
        task = asyncio.ensure_future(sandbox._exec(sys.executable, "-c", "import time; time.sleep(30)", timeout=60))
        for _ in range(100):
            await asyncio.sleep(0.05)
            if "proc" in started:
                break
        await asyncio.sleep(0.2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        asyncio_mod.create_subprocess_exec = original
    await asyncio.wait_for(started["proc"].wait(), 5)
    assert started["proc"].returncode is not None
