"""P5 "Fix failing tests with AI": the bounded repair session (wingman/repair_session.py).

The Tester is replaced by a scripted fake (no AI, no cost); every candidate is validated for real on an isolated copy
of a small generated application, exactly as in production. Covered: a code defect, an incorrect generated test, mixed
causes and several groups (shared causes first), an empty proposal, a truncated replacement file, a candidate with
many regressions, retry after rejection, never validating the same candidate twice, approval -> apply -> full rerun ->
continue, progress records, budget exhaustion and the remaining blockers. Plus the deterministic pieces: targeted edits,
completeness, complete source context, and the upstream check of generated tests against the generated code."""

from __future__ import annotations

import pytest

from wingman.llm.budget import BudgetExceededError
from wingman.models.code import (CodeEdit, DiagnosedCause, Diagnosis, GeneratedFile, Proposal, RepairSession,
                                 TestCaseResult)
from wingman.models.testing import FailureGroup
from wingman import repair_session as rs
from wingman.tools import patching, wiring

from test_diagnosis_scope import COMPLETE, DELETE, _two_causes  # noqa: F401
from test_lifecycle import app_file, orch, project_with_tests  # noqa: F401
from test_workflow import run

BROKEN_DELETE = DELETE + "\n        raise RuntimeError('broken')"
CREATE = "def create_task(self, title: str, due_date: date | None) -> Task:"


# --- deterministic pieces ----------------------------------------------------------------------------------------------

def edit(path, find, replace):
    return CodeEdit(path=path, find=find, replace=replace)


def test_edits_apply_exactly_once_or_not_at_all():
    src = {"a.py": "def f():\n    return 1\n\n\ndef g():\n    return 1\n"}
    out, problems = patching.apply_edits(src, [edit("a.py", "def f():\n    return 1", "def f():\n    return 2")])
    assert out["a.py"].startswith("def f():\n    return 2") and "def g():\n    return 1" in out["a.py"] and not problems
    _, problems = patching.apply_edits(src, [edit("a.py", "    return 1", "    return 3")])
    assert "occurs 2 times" in problems[0]
    _, problems = patching.apply_edits(src, [edit("a.py", "return 42", "return 3")])
    assert "does not occur" in problems[0]
    _, problems = patching.apply_edits(src, [edit("b.py", "x", "y")])
    assert "no such file" in problems[0]
    # the model copied the numbered source listing: the numbers are not part of the file
    out, problems = patching.apply_edits(src, [edit("a.py", "   1| def f():\n   2|     return 1", "   1| def f():\n   2|     return 5")])
    assert not problems and "return 5" in out["a.py"]


def test_a_truncated_or_shrunken_replacement_is_refused_before_anything_runs():
    old = "\n\n".join(f"def f{i}():\n    return {i}  # " + "x" * 60 for i in range(12))
    cut = old.split("def f6")[0]
    problems = patching.completeness_problems("m.py", old, cut)
    assert any("drops 6 definition(s)" in p for p in problems) and any("truncated" in p for p in problems)
    assert patching.completeness_problems("m.py", old, old.replace("return 3", "return 33")) == []
    assert patching.completeness_problems("new.py", None, "x = 1\n") == []


def test_the_context_holds_complete_definitions_on_the_failing_path():
    app = "class Svc:\n    def __init__(self, repo):\n        self.repo = repo\n\n    def delete(self, i):\n" + \
          "".join(f"        x{i} = {i}\n" for i in range(400)) + "        raise RuntimeError('broken')\n"
    test = "from pkg.svc import Svc\n\n\ndef test_delete():\n    Svc(None).delete(1)\n"
    case = TestCaseResult(id="tests/test_svc.py::test_delete", name="test_delete", outcome="failed", file="tests/test_svc.py",
                          traceback="tests/test_svc.py:5: in test_delete\npkg/svc.py:406: in delete\nE RuntimeError: broken")
    ctx = patching.repair_context({"pkg/svc.py": app, "tests/test_svc.py": test}, [case])
    assert "raise RuntimeError('broken')" in ctx and "x399 = 399" in ctx      # the whole method, not a clipped prefix
    assert "def __init__(self, repo)" in ctx                                   # how the object is built
    assert "def test_delete():" in ctx and "from pkg.svc import Svc" in ctx
    assert ctx.index("#### pkg/svc.py") < ctx.index("#### tests/test_svc.py")  # application code first


def test_an_assertion_without_an_application_frame_still_brings_the_code_under_test():
    app = ("class Svc:\n    def __init__(self):\n        self.items = []\n\n    def add(self, title):\n"
           "        return self._clean(title)\n\n    def _clean(self, title):\n        return title  # should raise\n\n"
           "    def unrelated(self):\n        return 0\n")
    test = ("import pytest\nfrom pkg.svc import Svc\n\n\ndef test_empty_title_is_refused():\n"
            "    with pytest.raises(ValueError):\n        Svc().add('')\n")
    case = TestCaseResult(id="tests/test_svc.py::test_empty_title_is_refused", name="test_empty_title_is_refused",
                          outcome="failed", file="tests/test_svc.py",
                          traceback="tests/test_svc.py:6: in test_empty_title_is_refused\nE Failed: DID NOT RAISE ValueError")
    ctx = patching.repair_context({"pkg/svc.py": app, "tests/test_svc.py": test}, [case])
    assert "def add(self, title)" in ctx and "def _clean(self, title)" in ctx      # called, and what it calls
    assert "def __init__(self)" in ctx and "def unrelated" not in ctx


def test_generated_tests_are_checked_against_the_generated_code():
    app = {"pkg/__init__.py": "", "pkg/svc.py": "class Svc:\n    def __init__(self, repo, clock=None):\n        pass\n\n\nLIMIT = 3\n"}
    good = "from pkg.svc import Svc, LIMIT\n\n\ndef test_a():\n    Svc(object())\n"
    bad = "from pkg.svc import Svc, Missing\n\n\ndef test_a():\n    Svc()\n    Svc(1, 2, 3)\n"
    assert wiring.check_test_calls({**app, "tests/test_ok.py": good}) == []
    issues = [i.detail for i in wiring.check_test_calls({**app, "tests/test_bad.py": bad})]
    assert any("imports `Missing`" in i for i in issues)
    assert any("does not pass the required argument repo" in i for i in issues)
    assert any("passes 3 positional arguments" in i for i in issues)


def test_shared_causes_are_repaired_first():
    def g(key, n, sharing, category="assertion"):
        return FailureGroup(key=key, category=category, title=key, explanation="", confidence="high",
                            test_ids=[f"{key}{i}" for i in range(n)], sharing=sharing)
    ordered = rs.priority([g("single", 1, "individual"), g("big", 4, "probable"), g("shared", 2, "shared"),
                           g("crash", 2, "shared", "application")])
    assert [x.key for x in ordered] == ["crash", "shared", "big", "single"]


# --- the session, end to end ---------------------------------------------------------------------------------------------

def script(monkeypatch, answer):
    """The Tester's diagnosis, scripted: answer(call_no, failing_ids, kwargs) -> Diagnosis | Exception."""
    from wingman.agents.tester import Tester
    calls: list[dict] = []

    async def fake(self, design, requirements, report, tools, sources, **k):
        failing = {c.id for c in report.cases if c.outcome in ("failed", "error")}
        calls.append({"failing": failing, **k})
        result = answer(len(calls), failing, k)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(Tester, "diagnose", fake)
    return calls


def fix(path, find, replace, cls="code_defect", summary="fix"):
    return Diagnosis(classification=cls, explanation=summary, suspect_files=[path], fix_summary=summary,
                     edits=[edit(path, find, replace)])


async def _one_code_defect(orch):
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text().replace(DELETE, BROKEN_DELETE))
    await run(orch, project, lambda: orch.run_tests(project.id))
    return project


async def test_a_code_defect_is_repaired_validated_approved_applied_and_the_suite_runs_again(orch, monkeypatch):
    project = await _one_code_defect(orch)
    calls = script(monkeypatch, lambda n, failing, k: fix("taskflow/services.py", BROKEN_DELETE, DELETE))
    await run(orch, project, lambda: orch.fix_failing_tests(project.id))
    session = project.read("repair_session", RepairSession)
    assert session.status == "awaiting_approval" and session.before["failed"] == 2
    proposal = project.read("proposal", Proposal)
    assert proposal.session_id == session.id and proposal.validation.outcome == "improvement"
    assert proposal.scope == "code" and list(proposal.files) == ["taskflow/services.py"]
    assert "raise RuntimeError('broken')" in app_file(project, "taskflow/services.py").read_text()   # nothing applied yet
    steps = [e.step for e in session.log]
    assert steps[:4] == ["analyzing", "investigating", "generating", "validating"] and steps[-1] == "awaiting_approval"
    assert calls[0]["context"] and "raise RuntimeError('broken')" in calls[0]["context"]

    # a second click while the repair awaits the developer: no AI call, the proposal is shown
    await run(orch, project, lambda: orch.fix_failing_tests(project.id))
    assert len(calls) == 1 and "waiting for your decision" in project.chat()[-1]["text"]

    # approval: applied through the normal path, the full suite runs again, the session continues and completes
    await run(orch, project, lambda: orch.apply_proposal(project.id))
    session = project.read("repair_session", RepairSession)
    assert session.status == "completed", session.detail
    assert session.after["failed"] == 0 and session.applied == 1
    assert "raise RuntimeError('broken')" not in app_file(project, "taskflow/services.py").read_text()
    assert len(calls) == 1


async def test_an_incorrect_generated_test_is_corrected_in_the_test_only(orch, monkeypatch):
    project = await project_with_tests(orch)
    test_file = app_file(project, "tests/unit/test_task_service.py")
    test_file.write_text(test_file.read_text() + "\n\ndef test_wrong_assumption():\n    assert 1 + 1 == 3\n")
    await run(orch, project, lambda: orch.run_tests(project.id))
    script(monkeypatch, lambda n, failing, k: fix("tests/unit/test_task_service.py", "assert 1 + 1 == 3",
                                                  "assert 1 + 1 == 2", cls="test_defect"))
    await run(orch, project, lambda: orch.fix_failing_tests(project.id))
    proposal = project.read("proposal", Proposal)
    assert proposal.scope == "tests" and proposal.validation.outcome == "improvement", proposal.validation.summary
    assert not [i for i in proposal.validation.issues if i.blocking]


async def test_several_groups_mixed_causes_rejection_retry_and_no_repeated_candidate(orch, monkeypatch):
    project, original, delete, others = await _two_causes(orch)
    first_group = rs.priority([g for g in orch.test_analysis(project).groups if g.category in rs.DIAGNOSABLE])[0]
    good = fix("taskflow/services.py", BROKEN_DELETE, DELETE)
    good_2 = fix("taskflow/services.py", BROKEN_DELETE, DELETE + "\n        # the stray raise is gone")

    delete_calls = []

    def answer(n, failing, k):
        if failing == set(delete.test_ids):
            delete_calls.append(n)
            return good if len(delete_calls) <= 2 else good_2      # 1st session; retry: the same again, then another
        cause = DiagnosedCause(classification="requirement_ambiguity", expected="KeyError is not raised",
                               actual="KeyError('other')", requirement_says="complete marks the task done")
        return Diagnosis(classification="requirement_ambiguity", explanation="two readings", suspect_files=[],
                         fix_summary="", causes=[cause])

    calls = script(monkeypatch, answer)
    await run(orch, project, lambda: orch.fix_failing_tests(project.id))
    session = project.read("repair_session", RepairSession)
    assert calls[0]["failing"] == set(first_group.test_ids)           # shared/largest cause first
    by_key = {g.key: g for g in session.groups}
    if first_group.key != delete.key:                                  # the other groups needed a decision first
        assert by_key[first_group.key].status == "needs_decision" and by_key[first_group.key].question
    assert by_key[delete.key].status == "awaiting_approval" and session.status == "awaiting_approval"

    # the developer rejects it: the session pauses, nothing is written
    orch.reject_proposal(project.id)
    session = project.read("repair_session", RepairSession)
    assert session.status == "stopped" and {g.key: g for g in session.groups}[delete.key].status == "rejected"
    assert "raise RuntimeError('broken')" in app_file(project, "taskflow/services.py").read_text()

    # retry after rejection: a new question with the rejected candidate as feedback; the identical candidate is
    # recognised and never validated again; a different one is
    before = len(calls)
    await run(orch, project, lambda: orch.fix_failing_tests(project.id, [delete.key]))
    retry = project.read("repair_session", RepairSession)
    assert calls[before]["feedback"] and "do not propose it again" in calls[before]["feedback"]
    attempts = retry.groups[0].attempts
    assert attempts[0].outcome == "repeated_candidate" and attempts[1].outcome == "improvement"
    assert retry.status == "awaiting_approval"


async def test_truncated_and_regressing_candidates_are_rejected_and_the_project_is_untouched(orch, monkeypatch):
    project = await _one_code_defect(orch)
    services = app_file(project, "taskflow/services.py")
    broken = services.read_text()
    truncated = Diagnosis(classification="code_defect", explanation="rewrite", suspect_files=[], fix_summary="rewrite",
                          files=[GeneratedFile(path="taskflow/services.py", content=broken.split("    def update_task")[0],
                                               elements=[])])
    regressing = fix("taskflow/services.py", CREATE, CREATE + "\n        raise RuntimeError('regress')")
    calls = script(monkeypatch, lambda n, failing, k: truncated if n == 1 else regressing)
    await run(orch, project, lambda: orch.fix_failing_tests(project.id))
    session = project.read("repair_session", RepairSession)
    group = session.groups[0]
    assert [a.outcome for a in group.attempts] == ["invalid_candidate", "regression"]
    assert "drops" in group.attempts[0].summary                                   # refused before any run
    assert group.attempts[1].regressed and group.status == "unresolved"
    assert "Regressed" in calls[1]["feedback"] or "could not be applied" in calls[1]["feedback"]
    assert session.status == "blocked" and session.blockers
    assert services.read_text() == broken                                         # the project was never written
    history = orch.repair_history(project)
    unsafe = [h for h in history if h.get("validation") and h["validation"]["outcome"] == "regression"]
    assert unsafe and unsafe[0]["status"] == "rejected" and "unsafe" in unsafe[0]["rejected_reason"]
    with pytest.raises(Exception):
        orch.reject_proposal(project.id)                                          # nothing open is left behind


async def test_empty_proposals_and_budget_exhaustion_end_with_clear_blockers(orch, monkeypatch):
    project = await _one_code_defect(orch)
    script(monkeypatch, lambda n, failing, k: BudgetExceededError("max_calls_per_operation", 40, 40))
    await run(orch, project, lambda: orch.fix_failing_tests(project.id))
    session = project.read("repair_session", RepairSession)
    assert session.status == "partial" and "budget" in session.detail.lower()

    calls = script(monkeypatch, lambda n, failing, k: Diagnosis(classification="code_defect", explanation="unsure",
                                                                suspect_files=[], fix_summary=""))
    await run(orch, project, lambda: orch.fix_failing_tests(project.id))
    session = project.read("repair_session", RepairSession)
    assert len(calls) == rs.MAX_GROUP_ATTEMPTS                                     # bounded: never an endless loop
    assert [a.outcome for a in session.groups[0].attempts] == ["no_fix", "no_fix"]
    assert session.status == "blocked" and session.blockers and session.groups[0].status == "unresolved"
    assert calls[1]["feedback"]                                                    # the retry was a different question


async def test_the_generated_suite_calls_the_generated_code(orch):
    project = await project_with_tests(orch)
    sources = orch._sources(project)
    assert wiring.check_test_calls(sources) == []
