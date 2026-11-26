"""Regression tests for the quality audit (docs/quality-audit/REPORT.md). One test per defect id (QA-nn); each
reproduces the defect as found and asserts the corrected behaviour. Mock LLM, deterministic fakes, no paid calls."""

from __future__ import annotations

import pytest

from wingman.agents import base
from wingman.agents.developer import Developer
from wingman.agents.tester import Tester
from wingman.assistant import is_approval_request, is_secret_request, is_shell_request, redact
from wingman.changes import ChangeError
from wingman.llm import LLMCache, LLMUnavailableError
from wingman.llm.base import LLMResponse, ProviderError, Usage
from wingman.models.change import ALLOWED
from wingman.models.code import Diagnosis, GeneratedFile, ModuleOutput, Proposal, TestCaseResult, TestReport
from wingman.models.design import DesignModel
from wingman.models.requirements import RequirementsDoc
from wingman.models.requirements_ai import AiReview, ReviewIssue
from wingman.models.review import ReviewReport
from wingman.models.testing import PreflightReport
from wingman.orchestrator import BusyError, SuggestionError
from wingman.tools import failures, repair_validation as rv, sandbox
from wingman.tools.codewriter import CodeWriter, UnsafePathError

from test_fallback import FB, complete, outage, scope
from test_lifecycle import app_file, orch, project_with_code, project_with_tests  # noqa: F401
from test_router import Scripted, make_router
from test_workflow import project_with_design, run

SERVICES = "taskflow/services.py"


def last(project) -> str:
    return project.chat()[-1]["text"]


def plan_of(orch, project, cid):
    return orch.get_change(project, cid)


def add_method(project, name="count_tasks"):
    path = app_file(project, SERVICES)
    text = path.read_text()
    path.write_text(text.replace("    def delete_task(self, task_id: int) -> None:",
                                 f"    def {name}(self) -> int:\n        return 0\n\n    def delete_task(self, task_id: int) -> None:"))


# --- approvals (QA-01 .. QA-04) --------------------------------------------------------------------------------------

async def test_qa01_code_cannot_be_approved_while_the_design_is_stale(orch):
    project = await project_with_code(orch)
    doc = project.read("requirements", RequirementsDoc)
    doc.requirements[0].title += " (edited)"
    orch.edit_requirements(project.id, doc)
    assert project.meta().phases["design"].status == "stale"
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    assert project.meta().phases["code"].status != "approved" and "cannot be approved yet" in last(project)
    await run(orch, project, lambda: orch.approve(project.id, "code", "reviewed by hand"))
    assert project.meta().phases["code"].status == "approved"       # an explicit, recorded override still works


async def test_qa02_tests_cannot_be_approved_on_a_run_for_other_code(orch):
    project = await project_with_tests(orch)
    assert project.read("testrun", TestReport).ok
    add_method(project)                                              # behaviour changed after the green run
    await run(orch, project, lambda: orch.approve(project.id, "tests"))
    assert project.meta().phases["tests"].status != "approved" and "not evidence for the current code" in last(project)


async def test_qa03_a_failed_design_generation_is_failed_not_active_and_cannot_be_approved(orch, monkeypatch):
    from wingman.agents.reviewer import DesignReviewer

    async def broken(self, *a, **k):
        raise RuntimeError("reviewer down")

    monkeypatch.setattr(DesignReviewer, "review", broken)
    project = orch.store.create("Todo", "A simple to-do app for myself.")
    await run(orch, project, lambda: orch.start_project(project.id))
    await run(orch, project, lambda: orch.submit_answers(project.id, []))
    await run(orch, project, lambda: orch.approve(project.id, "requirements"))
    assert project.exists("design") and project.meta().phases["design"].status == "failed"
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    assert project.meta().phases["design"].status == "failed" and "cannot be approved while it is failed" in last(project)


async def test_qa04_a_design_cannot_be_approved_on_unapproved_requirements(orch):
    project = await project_with_design(orch)
    await run(orch, project, lambda: orch.approve(project.id, "design"))   # approved once
    doc = project.read("requirements", RequirementsDoc)
    doc.requirements[0].title += " (edited)"
    orch.edit_requirements(project.id, doc)
    await run(orch, project, lambda: orch.propagate(project.id))
    assert project.meta().phases["requirements"].status == "review"
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    assert project.meta().phases["design"].status != "approved" and "not approved" in last(project)


# --- busy checks and stale decisions (QA-05 .. QA-08) ----------------------------------------------------------------

async def test_qa05_a_repair_cannot_be_rejected_while_it_is_being_validated(orch):
    project = await project_with_tests(orch)
    project.write("proposal", Proposal(id="p1", kind="test_fix", summary="s", files={SERVICES: "x"}), agent="t", summary="t")
    orch._running.add(project.id)                                    # a validation job is running
    try:
        with pytest.raises(BusyError):
            orch.reject_proposal(project.id)
    finally:
        orch._running.discard(project.id)
    assert project.read("proposal", Proposal).status == "proposed"


async def test_qa06_retargeting_while_busy_changes_nothing(orch):
    project = await project_with_code(orch)
    plan = orch.create_change(project.id, "bug", "The list crashes on an empty title.")
    await orch.join(project.id)
    before = plan_of(orch, project, plan.id)
    orch._running.add(project.id)
    try:
        with pytest.raises(BusyError):
            orch.retarget_change(project.id, plan.id, "edit")
    finally:
        orch._running.discard(project.id)
    after = plan_of(orch, project, plan.id)
    assert after.kind == before.kind and len(after.steps) == len(before.steps)


async def test_qa07_an_ai_review_fix_for_older_requirements_is_refused(orch):
    project = await project_with_design(orch)
    doc = project.read("requirements", RequirementsDoc)
    fix = doc.requirements[0].model_copy(update={"statement": "Old fix statement."})
    project.put("airreview", AiReview(status="issues", requirements_version=project.meta().versions["requirements"], ts=0,
                                      issues=[ReviewIssue(id="I1", kind="unclear", severity="medium", title="t", explanation="e",
                                                          requirement_ids=[fix.id], fix=[fix])]))
    doc.requirements[0].statement = "The developer's newer statement."
    orch.edit_requirements(project.id, doc)
    with pytest.raises(SuggestionError):
        orch.resolve_issue(project.id, "I1", True)
    assert project.read("requirements", RequirementsDoc).requirements[0].statement == "The developer's newer statement."


async def test_qa08_requirement_ids_are_validated_on_a_direct_edit(orch):
    project = await project_with_design(orch)
    doc = project.read("requirements", RequirementsDoc)
    for broken in (doc.model_copy(update={"requirements": [doc.requirements[0], doc.requirements[0]]}),
                   doc.model_copy(update={"requirements": [doc.requirements[0].model_copy(update={"id": "foo"})]}),
                   doc.model_copy(update={"requirements": []})):
        with pytest.raises(SuggestionError):
            orch.edit_requirements(project.id, broken)
    assert project.meta().versions["requirements"] == 1


# --- Change Studio (QA-09 .. QA-14, QA-31) -----------------------------------------------------------------------------

async def failed_requirement_change(orch):
    project = await project_with_tests(orch)
    plan = orch.create_change(project.id, "requirement", "Tasks get a priority (low, medium, high).")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    assert plan_of(orch, project, plan.id).status == "verification_failed"
    return project, plan.id


def harmless_repair(monkeypatch):
    async def diagnose(self, *a, **k):
        return Diagnosis(classification="code_defect", explanation="x", suspect_files=["taskflow/models.py"], fix_summary="x",
                         files=[GeneratedFile(path="taskflow/models.py", content="# repaired\n", elements=[])])
    monkeypatch.setattr(Tester, "diagnose", diagnose)


async def test_qa09_a_repair_keeps_the_baseline_of_the_first_verification(orch, monkeypatch):
    project, cid = await failed_requirement_change(orch)
    baseline = plan_of(orch, project, cid).baseline_failures
    assert baseline is not None
    harmless_repair(monkeypatch)
    await run(orch, project, lambda: orch.repair_change(project.id, cid))
    await run(orch, project, lambda: orch.approve_change_code(project.id, cid))
    assert plan_of(orch, project, cid).baseline_failures == baseline     # not the failed verification's own run


async def test_qa10_rejecting_a_repair_diff_keeps_the_applied_change(orch, monkeypatch):
    project, cid = await failed_requirement_change(orch)
    harmless_repair(monkeypatch)
    await run(orch, project, lambda: orch.repair_change(project.id, cid))
    assert plan_of(orch, project, cid).status == "awaiting_code_approval"
    plan = orch.reject_change(project.id, cid)
    await orch.join(project.id)
    assert plan_of(orch, project, cid).status == "verification_failed"
    assert "REQ-11" in {r.id for r in project.read("requirements", RequirementsDoc).requirements}   # nothing restored
    assert app_file(project, "taskflow/models.py").read_text() != "# repaired\n"


async def test_qa12_restore_refuses_to_undo_later_requirement_work(orch):
    project, cid = await failed_requirement_change(orch)
    doc = project.read("requirements", RequirementsDoc)
    doc.requirements[0].title += " (later edit)"
    orch.edit_requirements(project.id, doc)
    with pytest.raises(ChangeError) as info:
        orch.restore_change(project.id, cid)
    assert "requirements" in str(info.value)
    assert project.read("requirements", RequirementsDoc).requirements[0].title.endswith("(later edit)")


async def test_qa13_a_change_whose_tests_could_not_run_is_not_completed(orch, monkeypatch):
    project = await project_with_tests(orch)
    add_method(project)
    plan = orch.create_change(project.id, "code", "Reconcile my hand edits with the design.")
    await orch.join(project.id)

    async def stopped(*a, **k):
        return sandbox.RawRun(137, "", "killed", 1.0, timed_out=True)

    monkeypatch.setattr(sandbox, "run_tests", stopped)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id, "code_to_design"))
    plan = plan_of(orch, project, plan.id)
    assert plan.status == "verification_failed" and "could not run" in plan.steps[-1].detail


async def test_qa14_design_to_code_without_a_diff_is_a_failed_verification(orch):
    project = await project_with_code(orch)
    add_method(project)
    plan = orch.create_change(project.id, "code", "Reconcile my hand edits with the design.")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id, "design_to_code"))
    plan = plan_of(orch, project, plan.id)
    assert plan.status == "verification_failed" and plan.steps[-1].action == "No code change proposed"


async def test_qa31_a_conflict_after_gate_one_can_be_restored(orch, monkeypatch):
    project = await project_with_tests(orch)
    before = project.read("requirements", RequirementsDoc)

    async def revise(self, design, requirements, files, instruction, classes, toolbox=None):
        path = next(iter(files))
        return ModuleOutput(files=[GeneratedFile(path=path, content=files[path] + "\n# change\n", elements=[])], deviations=[])

    monkeypatch.setattr(Developer, "revise", revise)
    plan = orch.create_change(project.id, "requirement", "Tasks get a priority (low, medium, high).")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    assert plan_of(orch, project, plan.id).status == "awaiting_code_approval"
    meta = project.meta()
    meta.versions["code"] += 1                                      # someone else produced a newer code version
    project.save_meta(meta)
    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    assert plan_of(orch, project, plan.id).status == "conflict"
    assert "conflict" in ALLOWED and "restored" in ALLOWED["conflict"]
    await run(orch, project, lambda: orch.restore_change(project.id, plan.id))
    assert plan_of(orch, project, plan.id).status == "restored"
    assert project.read("requirements", RequirementsDoc) == before


# --- the orchestrator never stays busy (QA-11) ------------------------------------------------------------------------

async def test_qa11_bookkeeping_errors_never_leave_a_project_busy(orch, monkeypatch):
    import wingman.orchestrator as orchestrator_module
    project = await project_with_design(orch)

    def broken(*a, **k):
        raise ValueError("corrupt artefact")

    monkeypatch.setattr(orchestrator_module, "operation_result", broken)
    orch.developer_message(project.id, "Why is there a TaskService?")
    await orch.join(project.id)
    assert not orch.is_busy(project.id)


# --- test results and repair validation (QA-15 .. QA-23) ---------------------------------------------------------------

async def test_qa15_a_runner_failure_is_never_a_killed_mutant(orch, monkeypatch):
    from wingman.models.verification import MutationReport
    project = await project_with_tests(orch)

    async def docker_broken(*a, **k):
        return sandbox.RawRun(125, "", "docker: error", 0.1)

    monkeypatch.setattr(sandbox, "run_tests", docker_broken)
    await orch._run_mutation(project, 3)
    report = project.read("mutation", MutationReport)
    assert report is not None and report.mutants and all(m.outcome != "killed" for m in report.mutants)


def test_qa16_a_message_mentioning_collect_is_not_a_collection_error():
    case = TestCaseResult(id="tests/test_a.py::test_x", name="test_x", outcome="failed", file="tests/test_a.py",
                          message="assert 2 == 3\n + where 2 = len(<app.Collection object>.items)",
                          traceback="E   assert 2 == 3\ntests/test_a.py:5: AssertionError")
    assert failures.classify(case, {"app", "tests"}).category == "assertion"
    setup = TestCaseResult(id="tests/test_a.py::test_y", name="test_y", outcome="error", file="tests/test_a.py",
                           message='failed on setup with "ValueError: Error collecting items"')
    from wingman.models.code import is_collection_error
    assert not is_collection_error(setup)
    real = TestCaseResult(id="::tests.test_b", name="tests.test_b", outcome="error", message="collection failure")
    assert is_collection_error(real)


async def test_qa17_a_code_sync_proposal_is_not_applied_over_newer_edits(orch):
    project = await project_with_code(orch)
    original = app_file(project, SERVICES).read_text()
    project.write("proposal", Proposal(id="s1", kind="sync_code", summary="sync", files={SERVICES: original + "\n# sync\n"},
                                       base_hashes={SERVICES: rv.sha(original)}), agent="maintainer", summary="t")
    app_file(project, SERVICES).write_text(original + "\n# my newer edit\n")
    await run(orch, project, lambda: orch.apply_proposal(project.id))
    assert app_file(project, SERVICES).read_text().endswith("# my newer edit\n") and "Not applied" in last(project)


async def test_qa18_a_validation_is_stale_once_any_file_changed(orch):
    project = await project_with_tests(orch)
    sources = orch._sources(project)
    fp, _ = orch._fingerprint(project, sources)
    validation = rv.RepairValidation(outcome="improvement", summary="ok", base_code_version=project.meta().versions["code"],
                                     base_fingerprint=fp)
    proposal = Proposal(id="p", kind="test_fix", summary="s", files={SERVICES: sources[SERVICES]},
                        base_hashes={SERVICES: rv.sha(sources[SERVICES])}, validation=validation, status="validated")
    assert orch._repair_blocker(project, proposal, None) == ""
    path = app_file(project, "taskflow/models.py")
    path.write_text(path.read_text() + "\nEXTRA = 1\n")                # a file the proposal does not touch
    assert "Files changed after the validation" in orch._repair_blocker(project, proposal, None)


def _case(tid, outcome):
    return TestCaseResult(id=tid, name=tid, outcome=outcome, file="tests/test_a.py")


def test_qa19_fixing_only_untargeted_tests_is_not_an_improvement():
    base = TestReport(runner="local-unsandboxed", cases=[_case("A", "failed"), _case("B", "failed")])
    outcome, _, _ = rv.judge(base, [_case("A", "passed"), _case("B", "failed")], "", [], targeted={"B"})
    assert outcome == "no_improvement"


def test_qa20_a_failing_test_that_becomes_skipped_is_a_regression_and_skips_are_weakening():
    base = TestReport(runner="local-unsandboxed", cases=[_case("A", "failed"), _case("B", "failed")])
    outcome, _, delta = rv.judge(base, [_case("A", "passed"), _case("B", "skipped")], "", [], targeted={"A", "B"})
    assert outcome == "regression" and delta.newly_skipped == ["B"]
    old = "def test_a():\n    assert 1\n"
    new = "import pytest\n\n\n@pytest.mark.skip\ndef test_a():\n    assert 1\n"
    issues = rv.static_issues({"tests/test_a.py": old}, {"tests/test_a.py": new}, {}, "tests")
    assert any(i.kind == "weakened_test" and i.blocking and "skipped" in i.detail for i in issues)


async def test_qa21_pytest_exit_and_all_skipped_runs_are_not_green(orch):
    project = await project_with_tests(orch)
    tests = app_file(project, "tests")
    for path in tests.rglob("test_*.py"):
        path.write_text("import pytest\n\n\ndef test_skipped():\n    pytest.skip('environment')\n")
    await run(orch, project, lambda: orch.run_tests(project.id))
    report = project.read("testrun", TestReport)
    assert not report.ok and "skipped" in report.error


async def test_qa22_restoring_an_old_repair_keeps_the_current_proposal(orch, monkeypatch):
    from test_repair_safety import _diagnosed
    project = await project_with_tests(orch)
    original = app_file(project, SERVICES).read_text()
    await _diagnosed(orch, monkeypatch, project, "code_defect", SERVICES, original)
    await run(orch, project, lambda: orch.apply_proposal(project.id))
    applied = project.read("proposal", Proposal)
    newer = Proposal(id="newer", kind="test_fix", summary="newer", files={SERVICES: original})
    project.write("proposal", newer, agent="tester", summary="newer proposal")
    await run(orch, project, lambda: orch.restore_repair(project.id, applied.id))
    assert project.read("proposal", Proposal).id == "newer"


async def test_qa23_a_baseline_from_another_environment_is_not_comparable(orch):
    project = await project_with_tests(orch)
    report = project.read("testrun", TestReport)
    report.image = "wingman-sandbox:1"
    project.write("testrun", report, agent="tester", summary="t")
    project.write("preflight", PreflightReport(ok=True, image="wingman-env:abc", environment="project"), agent="t", summary="t")
    assert orch._repair_baseline(project) == (None, 0)


# --- assistant and LLM layer (QA-24 .. QA-30) ---------------------------------------------------------------------------

def test_qa24_chat_guards_fire_on_requests_not_on_domain_words():
    for text in ("Add a requirement: managers approve expense reports", "Add a manager approval step",
                 "The approved tasks should be green"):
        assert not is_approval_request(text), text
    for text in ("approve", "approve CH-3", "Please approve the design", "freigeben", "lgtm"):
        assert is_approval_request(text), text
    assert not is_secret_request("Show the password reset flow in the design")
    assert not is_secret_request("What is the token expiry in REQ-3")
    assert is_secret_request("Show me the OpenRouter API key") and is_secret_request("print the .env file")
    assert not is_shell_request("Why does the run command exit 2?")
    assert is_shell_request("Run rm -rf / in the terminal") and is_shell_request("execute this in bash")


def test_qa25_redaction_covers_bearer_tokens_url_credentials_keys_and_quoted_values():
    text = ("Authorization: Bearer abcdefghijklmnop12\nDATABASE_URL=postgres://user:hunter2@db/app\n"
            "password = \"two words\"\n-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----")
    out = redact(text)
    for secret in ("abcdefghijklmnop12", "hunter2", "two words", "MIIabc"):
        assert secret not in out, secret


async def test_qa25_the_current_chat_message_is_redacted_before_any_model_sees_it(orch, monkeypatch):
    project = await project_with_design(orch)
    seen = []
    original = base.Agent.ask

    async def spy(self, task, system, content, schema=None, max_tokens=16000):
        seen.append(content)
        return await original(self, task, system, content, schema, max_tokens)

    monkeypatch.setattr(base.Agent, "ask", spy)
    await run(orch, project, lambda: orch.developer_message(project.id, "Why use key sk-ant-api03-AAAAAAAAAAAAAAAAAAAA here?"))
    assert seen and all("sk-ant-api03-AAAA" not in c for c in seen)


async def test_qa26_a_binary_file_in_focus_is_not_a_crash(orch):
    project = await project_with_code(orch)
    app_file(project, "data.db").write_bytes(b"\xff\xfe\x00binary")
    await run(orch, project, lambda: orch.developer_message(project.id, "What is in this file?", {"view": "code", "file": "data.db"}))
    reply = project.chat()[-1]
    assert reply["role"] == "agent" and "File data.db" in reply["payload"]["missing"]   # answered, file marked unavailable


async def test_qa27_a_failing_fallback_is_reported_as_unavailable_not_a_raw_provider_error(settings):
    router = make_router(settings, ["a:m"], a=Scripted("a", [outage()] * 3),
                         g=Scripted("g", [ProviderError("no valid Point after 3 attempts")]))
    with pytest.raises(LLMUnavailableError):
        await complete(router, scope("auto"), schema=None)


async def test_qa28_free_text_cut_off_at_the_limit_is_not_cached(settings, tmp_path):
    class Truncating(Scripted):
        async def complete(self, model, request):
            self.requests.append(request)
            return LLMResponse(text="partial answ", stop_reason="max_tokens", usage=Usage(10, 5, 0.001), model="a:m")

    provider = Truncating("a", [])
    router = make_router(settings, ["a:m"], a=provider)
    cache = LLMCache(tmp_path / "cache")
    for _ in range(2):
        await complete(router, scope("disabled", cache=cache), schema=None)
    assert len(provider.requests) == 2                                # the second call was not a cache hit


async def test_qa29_env_variants_are_never_listed_or_read(orch):
    project = await project_with_code(orch)
    app_file(project, ".env.local").write_text("OPENROUTER_API_KEY=sk-or-secretsecretsecret\n")
    writer = CodeWriter(project)
    assert ".env.local" not in writer.list_files()
    with pytest.raises(UnsafePathError):
        writer.resolve(".env.local")


async def test_qa30_a_new_ai_review_keeps_accepted_findings_and_their_ids(orch):
    project = await project_with_design(orch)
    review = project.read("review", ReviewReport)
    llm = [f for f in review.findings if f.source == "llm"]
    assert llm
    orch.set_finding_status(project.id, llm[0].id, "accepted", "Checked with the team: fine for v1.")
    design = project.read("design", DesignModel)
    await orch._save_design(project, design, agent="architect", summary="same content")
    await orch._review(project, auto_fix=False, semantic=True)
    after = {f.id: f for f in project.read("review", ReviewReport).findings if f.source == "llm"}
    assert after[llm[0].id].status == "accepted"


def test_qa32_preflight_tool_reports_no_issues():
    from wingman.tools.registry import ToolContext, _preflight
    report = PreflightReport(ok=True, image="img", environment="base")

    class P:
        def read(self, *a):
            return report

    assert "No issues." in _preflight(ToolContext(project=P(), trace=dict, test_analysis=lambda: None, sources=dict), None)
