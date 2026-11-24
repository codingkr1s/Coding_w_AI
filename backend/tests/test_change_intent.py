"""Intent-first Change Studio: which workflow a request gets, direct code edits, missing preconditions.

Real: intent detection, file lookup, deterministic edits, guarded writer, version/sha checks, verification of the
written files. Mocked: every LLM answer (none is needed for the edits tested here; `llm_calls == 0` proves it).
The two requests that went wrong in a real project (CH-1, CH-2) are regression cases, word for word.
"""

from __future__ import annotations

import pytest

from wingman.changes import ChangeError, blocker_of
from wingman.models.change import ChangePlan
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools.change_intent import classify, comment_line, deterministic_edit, resolve_files, split_payload
from wingman.tools.plantuml import PlantUMLRenderer

from test_lifecycle import app_file, project_with_code, project_with_tests
from test_workflow import project_with_design, run

CH1 = 'Add a comment at the top of login.html containing the text "hello".'
CH2 = "add a comment in login.html at the secind line that states this is a test"
TEMPLATE = '{% extends "base.html" %}\n{% block title %}Log in{% endblock %}\n{% block content %}\n<h1>Log in</h1>\n{% endblock %}\n'


@pytest.fixture
def orch(settings, router):
    settings.allow_unsandboxed = True
    renderer = PlantUMLRenderer(settings.plantuml_url, public_fallback=False)
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router, renderer)


def plan_of(orch, project, change_id) -> ChangePlan:
    return orch.get_change(project, change_id)


# --- intent detection (no AI) -----------------------------------------------------------------------------

@pytest.mark.parametrize("text, kind", [
    (CH1, "edit"),
    (CH2, "edit"),
    ("Add a comment saying 'this is a test'.", "edit"),                     # scenario H: "test" is content
    ("Add a comment that says this is a test", "edit"),
    ("Rename the variable cnt to count in services.py", "edit"),
    ("Change the button label on catalogue.html to Search", "edit"),
    ("Add tests covering missing acceptance criteria.", "tests"),           # scenario J
    ("Improve the test coverage of the loan service", "tests"),
    ("Fix an error when deleting an item.", "bug"),
    ("The app crashes on line 42 of services.py", "bug"),                   # a position alone is not an edit
    ("Reconcile my hand edits with the design", "code"),
    ("Make the persistence layer a replaceable repository interface", "design"),
    ("Users should be able to cancel reservations.", "requirement"),
])
def test_requests_get_the_workflow_they_ask_for(text, kind):
    assert classify(text).kind == kind


SBM_CH2 = ("Staff must not be able to cancel a booking less than 24 hours before its scheduled start time. The system "
           "should reject such cancellation attempts with a clear error message. Existing cancellation behavior outside "
           "this period must remain unchanged.")


@pytest.mark.parametrize("text, kind, category", [
    (SBM_CH2, "requirement", "feature / requirement change"),            # real CH-2: was suggested as a text edit
    ("Reject bookings longer than 3 hours and show an error message", "requirement", "feature / requirement change"),
    ("Change the error message in services.py to 'Court not found'", "edit", "text-only edit"),
    ("Fix the typo in the error message of services.py", "edit", "text-only edit"),
    ('Add a comment to services.py saying "bookings must not overlap"', "edit", "text-only edit"),  # rule is the payload
    ("Update the docstring of BookingService in services.py", "edit", "documentation change"),
    ("Refactor the booking service into smaller classes", "design", "code refactor"),
])
def test_a_rule_with_an_error_message_is_a_behaviour_change_not_a_text_edit(text, kind, category):
    intent = classify(text)
    assert (intent.kind, intent.as_dict()["category"]) == (kind, category), intent.reason


async def test_an_explicitly_chosen_kind_is_kept_and_the_suggestion_is_recorded(orch):
    project = await project_with_code(orch)
    plan = orch.create_change(project.id, "edit", SBM_CH2)
    await orch.join(project.id)
    plan = plan_of(orch, project, plan.id)
    assert plan.kind == "edit"                                                    # the developer's choice wins
    assert "Chosen by you" in plan.intent_reason and "requirement" in plan.intent_reason


def test_text_to_be_written_is_not_read_as_an_instruction():
    instruction, payload = split_payload("Add a comment saying 'this is a test'.")
    assert "test" not in instruction and payload == "this is a test"
    assert split_payload(CH1)[1] == "hello"
    assert split_payload(CH2)[1] == "this is a test"


def test_an_unclear_request_is_only_a_low_confidence_suggestion():
    intent = classify("Users should be able to cancel reservations.")
    assert intent.confidence == "low"


def test_file_names_are_resolved_against_real_files_and_never_invented():
    files = ["pkg/templates/login.html", "pkg/templates/base.html", "pkg/main.py", "other/main.py"]
    match = resolve_files(["login.html", "logon.html", "main.py"], files)
    assert match.resolved == ["pkg/templates/login.html"]
    assert match.missing == ["logon.html"] and "pkg/templates/login.html" in match.similar
    assert match.ambiguous == {"main.py": ["pkg/main.py", "other/main.py"]}


def test_comments_use_the_syntax_of_the_file():
    assert comment_line("a.py", "", "hi") == "# hi"
    assert comment_line("t/login.html", TEMPLATE, "hi") == "{# hi #}"      # Jinja: before {% extends %} is safe
    assert comment_line("static/page.html", "<html></html>", "hi") == "<!-- hi -->"
    assert comment_line("style.css", "", "hi") == "/* hi */"
    assert comment_line("data.json", "{}", "hi") is None                   # JSON has no comments


def test_comment_positions_follow_the_request():
    top = deterministic_edit(CH1, "t/login.html", TEMPLATE)
    assert top.content.splitlines()[0] == "{# hello #}" and top.content.endswith(TEMPLATE)
    second = deterministic_edit(CH2, "t/login.html", TEMPLATE)              # "secind" is read as "second"
    assert second.content.splitlines()[1] == "{# this is a test #}"
    assert second.content.splitlines()[0] == TEMPLATE.splitlines()[0]
    py = deterministic_edit("Add a comment at line 3 of a.py saying 'note'", "a.py", "def f():\n    x = 1\n    return x\n")
    assert py.content.splitlines()[2] == "    # note"                        # keeps the indentation of the block
    assert deterministic_edit("Rename cnt to count in a.py", "a.py", "cnt = 1\n") is None


# --- scenario G and L: a direct edit with a real diff, approval, verified file, no claim about behaviour ----------

async def test_a_comment_edit_is_a_code_change_with_a_real_diff_and_no_ai_call(orch):
    project = await project_with_code(orch)
    template = app_file(project, "taskflow/templates/login.html")
    template.parent.mkdir(parents=True, exist_ok=True)
    template.write_text(TEMPLATE)
    design_before = project.meta().versions["design"]

    plan = orch.create_change(project.id, "auto", CH1)
    await orch.join(project.id)
    plan = plan_of(orch, project, plan.id)
    assert plan.kind == "edit" and plan.status == "awaiting_code_approval"
    assert plan.edit_mode == "deterministic" and plan.llm_calls == 0
    assert [c.path for c in plan.code_changes] == ["taskflow/templates/login.html"]
    assert "+{# hello #}" in plan.code_changes[0].diff
    assert template.read_text() == TEMPLATE                                   # nothing written before approval
    assert "No architecture change" in plan.understanding

    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    plan = plan_of(orch, project, plan.id)
    assert template.read_text().startswith("{# hello #}\n")
    assert plan.status == "completed"
    assert plan.verification.files_checked == ["taskflow/templates/login.html"]
    assert not plan.verification.tests_ran                                    # scenario L: no behavioural claim
    assert "Behavioural tests were not run" in plan.steps[-1].detail
    assert project.meta().versions["design"] == design_before                 # the design is untouched
    assert project.meta().phases["code"].status == "review"                   # an edit does not approve the code


async def test_a_comment_edit_of_python_code_reuses_the_valid_test_run_instead_of_claiming_a_new_one(orch):
    project = await project_with_tests(orch)
    plan = orch.create_change(project.id, "auto", "Add a comment at the top of main.py saying 'entry point'")
    await orch.join(project.id)
    plan = plan_of(orch, project, plan.id)
    assert plan.kind == "edit" and plan.status == "awaiting_code_approval"
    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    plan = plan_of(orch, project, plan.id)
    assert app_file(project, "taskflow/main.py").read_text().startswith("# entry point\n")
    v = plan.verification
    assert plan.status == "completed" and not v.tests_ran and v.evidence == "reused" and v.failed == 0 and v.passed > 0
    assert "not re-run" in plan.steps[-1].detail


# --- scenario H and I: no file named, file missing ---------------------------------------------------------

async def test_a_comment_saying_this_is_a_test_is_not_a_test_request(orch):
    project = await project_with_code(orch)
    plan = orch.create_change(project.id, "auto", "Add a comment saying 'this is a test'.")
    await orch.join(project.id)
    plan = plan_of(orch, project, plan.id)
    assert plan.kind == "edit"
    assert plan.status == "blocked" and plan.blocker == "choose_file"
    assert "taskflow/main.py" in plan.candidates and not any(c.startswith("tests/") for c in plan.candidates)

    await run(orch, project, lambda: orch.retarget_change(project.id, plan.id, "edit", "taskflow/main.py"))
    plan = plan_of(orch, project, plan.id)
    assert plan.status == "awaiting_code_approval"
    assert "+# this is a test" in plan.code_changes[0].diff


async def test_a_missing_file_is_explained_and_nothing_is_invented(orch):
    project = await project_with_code(orch)
    before = {p: app_file(project, p).read_text() for p in ("taskflow/main.py", "taskflow/services.py")}
    plan = orch.create_change(project.id, "auto", CH1)                        # TaskFlow has no login.html
    await orch.join(project.id)
    plan = plan_of(orch, project, plan.id)
    assert plan.status == "blocked" and plan.blocker == "missing_file"
    assert "login.html was not found" in plan.error and plan.candidates
    assert plan.code_changes == [] and plan.applied == []
    assert {p: app_file(project, p).read_text() for p in before} == before
    with pytest.raises(ChangeError):
        orch.retarget_change(project.id, plan.id, "edit", "taskflow/login.html")   # not a real file


async def test_an_edit_before_any_code_exists_says_so(orch):
    project = await project_with_design(orch)
    plan = orch.create_change(project.id, "edit", CH1)
    await orch.join(project.id)
    plan = plan_of(orch, project, plan.id)
    assert plan.status == "blocked" and plan.blocker == "no_code"


# --- scenario J: a real test request without tests ------------------------------------------------------------

async def test_a_test_request_without_tests_is_blocked_with_the_real_prerequisite(orch):
    project = await project_with_code(orch)
    plan = orch.create_change(project.id, "auto", "Add tests covering missing acceptance criteria.")
    await orch.join(project.id)
    plan = plan_of(orch, project, plan.id)
    assert plan.kind == "tests" and plan.status == "blocked" and plan.blocker == "no_tests"
    assert plan.llm_calls == 0
    orch.reject_change(project.id, plan.id)                                    # can be dismissed
    assert plan_of(orch, project, plan.id).status == "rejected"


# --- scenario K: the file changes after the diff was made -------------------------------------------------------

async def test_an_edit_whose_file_changed_after_review_is_not_applied(orch):
    project = await project_with_code(orch)
    main = app_file(project, "taskflow/main.py")
    plan = orch.create_change(project.id, "auto", "Add a comment at the top of main.py saying 'hello'")
    await orch.join(project.id)
    main.write_text(main.read_text() + "\n# changed meanwhile\n")
    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    plan = plan_of(orch, project, plan.id)
    assert plan.status == "conflict" and "changed after the diff" in plan.error
    assert not main.read_text().startswith("# hello")


# --- history: a plan recorded before "blocked" existed --------------------------------------------------------

async def test_an_old_failed_prerequisite_plan_reads_as_blocked_and_can_be_retargeted(orch):
    project = await project_with_code(orch)
    template = app_file(project, "taskflow/templates/login.html")
    template.parent.mkdir(parents=True, exist_ok=True)
    template.write_text(TEMPLATE)
    plan = orch._new_plan(project, "tests", CH2, "studio")
    plan.status, plan.error = "failed", "There are no generated tests yet; generate them in P5 first."
    orch._save_plan(project, plan)
    assert blocker_of(plan_of(orch, project, plan.id)) == "no_tests"           # stored record is unchanged

    await run(orch, project, lambda: orch.retarget_change(project.id, plan.id, "edit"))
    plan = plan_of(orch, project, plan.id)
    assert plan.kind == "edit" and plan.status == "awaiting_code_approval"
    assert plan.steps[0].action == "Asked to close verification gaps"         # the original request stays recorded
    assert any(s.action == "Changed the kind of change" for s in plan.steps)


# --- chat: the same request typed in the assistant ---------------------------------------------------------------

async def test_a_chat_edit_request_after_approval_becomes_an_edit_not_a_design_change(orch):
    project = await project_with_code(orch)
    template = app_file(project, "taskflow/templates/login.html")
    template.parent.mkdir(parents=True, exist_ok=True)
    template.write_text(TEMPLATE)
    design_before = project.meta().versions["design"]
    await run(orch, project, lambda: orch.developer_message(project.id, CH1))
    plan = orch.list_changes(project)[0]
    assert plan.source == "chat" and plan.kind == "edit" and plan.request == CH1
    assert plan.status == "awaiting_code_approval"
    assert project.meta().versions["design"] == design_before


def test_suggestion_endpoint_logic_reports_missing_files(orch, tmp_path):
    project = orch.store.create("Empty", "x")
    result = orch.suggest_change(project.id, CH1)
    assert result["kind"] == "edit" and not result["code_exists"] and result["missing"] == ["login.html"]


# --- failures that existed before the change are not blamed on it ---------------------------------------------

async def test_tests_that_already_failed_before_an_edit_do_not_fail_the_edit(orch):
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text().replace('raise ValueError("The title must not be empty.")', "pass"))
    await run(orch, project, lambda: orch.run_tests(project.id))                # baseline: some tests fail
    plan = orch.create_change(project.id, "auto", "Add a comment at the top of main.py saying 'entry point'")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    plan = plan_of(orch, project, plan.id)
    v = plan.verification
    # A comment-only edit reuses the baseline run (identical syntax tree): its failures are not blamed on the edit.
    assert v.evidence == "reused" and v.failing_tests and set(v.failing_tests) == set(v.preexisting_failures)
    assert plan.status == "completed"
    assert "still applies" in plan.steps[-1].detail
