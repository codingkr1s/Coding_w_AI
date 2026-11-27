"""Diagnosis with several independent causes (docs/TESTING_RELIABILITY_AND_REVIEW.md, repair safety).

A diagnosis of `multiple_causes` must not silently drop every proposed file, must never mix a code repair and a test
correction in one proposal, and an unchanged diagnosis that proposed nothing is not repeated: the developer narrows it
to one failure group instead. The Tester is replaced by a fake (no AI); the candidate runs for real."""

from __future__ import annotations

from wingman.models.code import DiagnosedCause, Diagnosis, GeneratedFile, Proposal
from wingman.tools import repair_validation as rv

from test_lifecycle import app_file, orch, project_with_tests  # noqa: F401
from test_workflow import run

DELETE = "def delete_task(self, task_id: int) -> None:"
COMPLETE = "def complete_task(self, task_id: int) -> Task:"


# --- the scope rule (pure) ---------------------------------------------------------------------------------------------

def cause(classification, confidence="medium", tests=()):
    return DiagnosedCause(classification=classification, confidence=confidence, tests=list(tests))


def test_single_kind_diagnoses_keep_their_scope():
    assert rv.diagnosis_scope("code_defect", [], ["app/x.py"]) == ("code", "")
    assert rv.diagnosis_scope("test_defect", [], ["tests/test_x.py"]) == ("tests", "")


def test_multiple_causes_no_longer_drop_every_file():
    scope, note = rv.diagnosis_scope("multiple_causes", [cause("code_defect"), cause("requirement_ambiguity")],
                                     ["pkg/services.py"])
    assert scope == "code" and note == ""


def test_code_and_test_changes_are_never_combined():
    causes = [cause("code_defect", "medium"), cause("test_defect", "medium")]
    scope, note = rv.diagnosis_scope("multiple_causes", causes, ["pkg/services.py", "tests/test_a.py"])
    assert scope == "code" and "never combined" in note          # a tie: the requirement is the reference, not the test
    causes = [cause("code_defect", "low"), cause("test_defect", "high")]
    assert rv.diagnosis_scope("multiple_causes", causes, ["pkg/services.py", "tests/test_a.py"])[0] == "tests"


def test_a_file_without_a_matching_cause_is_not_proposed():
    scope, note = rv.diagnosis_scope("multiple_causes", [cause("test_defect")], ["pkg/services.py"])
    assert scope == "" and "set aside" in note
    scope, note = rv.diagnosis_scope("multiple_causes", [cause("environment"), cause("design_inconsistency")], [])
    assert scope == "" and "none of them is a code or test defect" in note
    scope, note = rv.diagnosis_scope("multiple_causes", [cause("code_defect")], [])
    assert scope == "" and "one failure group at a time" in note
    assert rv.diagnosis_scope("requirement_ambiguity", [], [])[0] == ""


# --- the workflow ------------------------------------------------------------------------------------------------------

async def _two_causes(orch):
    """Two independent defects in one module: the delete group and the group(s) the other defect causes."""
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    original = services.read_text()
    services.write_text(original.replace(DELETE, DELETE + "\n        raise RuntimeError('broken')")
                        .replace(COMPLETE, COMPLETE + "\n        raise KeyError('other')"))
    await run(orch, project, lambda: orch.run_tests(project.id))
    groups = orch.test_analysis(project).groups
    delete = next(g for g in groups if "delete" in g.key)
    others = [g for g in groups if g is not delete]
    assert others
    return project, original, delete, others


def _fake(monkeypatch, answers):
    """Replace the Tester's diagnosis; record which failing tests each call was shown."""
    from wingman.agents.tester import Tester
    calls: list[set[str]] = []

    async def fake(self, design, requirements, report, *a, **k):
        calls.append({c.id for c in report.cases if c.outcome in ("failed", "error")})
        return answers[min(len(calls), len(answers)) - 1]

    monkeypatch.setattr(Tester, "diagnose", fake)
    return calls


async def test_mixed_causes_propose_the_code_repair_only_and_leave_the_other_group_open(orch, monkeypatch):
    project, original, delete, others = await _two_causes(orch)
    tests = sorted(p.relative_to(app_file(project, ".")).as_posix() for p in app_file(project, "tests").rglob("test_*.py"))
    only_delete_fixed = original.replace(COMPLETE, COMPLETE + "\n        raise KeyError('other')")
    _fake(monkeypatch, [Diagnosis(
        classification="multiple_causes", explanation="two causes", suspect_files=[], fix_summary="fix delete",
        files=[GeneratedFile(path="taskflow/services.py", content=only_delete_fixed, elements=[]),
               GeneratedFile(path=tests[0], content="def test_x():\n    assert True\n", elements=[])],
        causes=[cause("code_defect", "high", delete.test_ids), cause("test_defect", "medium", [t for g in others for t in g.test_ids])])])
    await run(orch, project, lambda: orch.diagnose(project.id))
    proposal = project.read("proposal", Proposal)
    assert list(proposal.files) == ["taskflow/services.py"] and proposal.scope == "code"
    assert proposal.dropped == [tests[0]] and "never combined" in proposal.note
    assert sorted(proposal.open_groups) == sorted(g.key for g in others)
    # validated against the tests of the code defect only: both fixed, none of the other group claimed
    assert proposal.validation.outcome == "improvement", proposal.validation.summary
    assert proposal.validation.targeted_total == len(delete.test_ids)
    assert proposal.validation.targeted_fixed == len(delete.test_ids)


async def test_an_empty_proposal_explains_itself_and_is_not_repeated_but_one_group_can_be_diagnosed(orch, monkeypatch):
    project, original, delete, others = await _two_causes(orch)
    only_delete_fixed = original.replace(COMPLETE, COMPLETE + "\n        raise KeyError('other')")
    calls = _fake(monkeypatch, [
        Diagnosis(classification="multiple_causes", explanation="two causes", suspect_files=[], fix_summary="", files=[],
                  causes=[cause("code_defect", "medium", delete.test_ids), cause("test_defect", "low", [t for g in others for t in g.test_ids])]),
        Diagnosis(classification="code_defect", explanation="delete raises", suspect_files=["taskflow/services.py"],
                  fix_summary="remove the raise",
                  files=[GeneratedFile(path="taskflow/services.py", content=only_delete_fixed, elements=[])]),
    ])
    await run(orch, project, lambda: orch.diagnose(project.id))
    empty = project.read("proposal", Proposal)
    assert not empty.files and empty.note and sorted(empty.open_groups) == sorted([delete.key, *(g.key for g in others)])
    assert "No file change is proposed" in project.chat()[-1]["text"]

    # the same question on the same evidence: no second AI call, but a concrete next step
    await run(orch, project, lambda: orch.diagnose(project.id))
    assert len(calls) == 1
    assert "one failure group at a time" in project.chat()[-1]["text"]

    # a narrower question is new work: the Tester sees only that group's failures
    await run(orch, project, lambda: orch.diagnose(project.id, [delete.key]))
    assert len(calls) == 2 and calls[1] == set(delete.test_ids)
    focused = project.read("proposal", Proposal)
    assert focused.group_keys == [delete.key] and list(focused.files) == ["taskflow/services.py"]
    assert focused.validation.outcome == "improvement", focused.validation.summary

    # the empty all-groups diagnosis stays answered for this code version
    await run(orch, project, lambda: orch.diagnose(project.id))
    assert len(calls) == 2


async def test_an_open_proposal_is_not_repeated_but_a_rejected_one_may_be(orch, monkeypatch):
    project, original, delete, others = await _two_causes(orch)
    calls = _fake(monkeypatch, [Diagnosis(
        classification="code_defect", explanation="both raise", suspect_files=["taskflow/services.py"],
        fix_summary="remove both raises", files=[GeneratedFile(path="taskflow/services.py", content=original, elements=[])])])
    await run(orch, project, lambda: orch.diagnose(project.id))
    await run(orch, project, lambda: orch.diagnose(project.id))
    assert len(calls) == 1 and "already diagnosed" in project.chat()[-1]["text"]
    orch.reject_proposal(project.id)
    await run(orch, project, lambda: orch.diagnose(project.id))
    assert len(calls) == 2


async def test_an_unknown_group_is_refused_without_an_ai_call(orch, monkeypatch):
    project, _, _, _ = await _two_causes(orch)
    calls = _fake(monkeypatch, [])
    await run(orch, project, lambda: orch.diagnose(project.id, ["no-such-group"]))
    assert calls == [] and "not part of the current test run" in project.chat()[-1]["text"]
