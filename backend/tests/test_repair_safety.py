"""Repair safety (docs/TESTING_RELIABILITY_AND_REVIEW.md): a proposed repair runs on an isolated copy and is compared
with the baseline test by test before it can be applied. These tests build a small real application with a real
pytest suite (the TaskFlow failure sequence in miniature) and run every candidate for real; no AI is involved."""

from __future__ import annotations

from pathlib import Path

import pytest

from wingman.models.code import Diagnosis, GeneratedFile, Proposal, TestCaseResult, TestReport
from wingman.tools import failures, repair_validation as rv, sandbox

LOCAL = sandbox.RunnerStatus("local-unsandboxed", True, "test")

SERVICES = '''\
class Task:
    def __init__(self, title, description=""):
        self.title = title
        self.description = description
        self.status = "pending"


class TaskService:
    def __init__(self):
        self.tasks = []

    def add(self, title, description=""):
        task = Task(title, description)
        self.tasks.append(task)
        return task

    def complete(self, index):
        return self.tasks[index]          # defect: the status is never set to "done"


class OutputFormatter:
    def format_task_list(self, tasks):
        lines = []
        for i, t in enumerate(tasks, 1):
            lines.append(f"[{i}] {t.title}")
            lines.append(f"    Description: {t.description}")
            lines.append(f"    Status: {t.status}")
        return "\\n".join(lines)
'''

TEST_SERVICE = '''\
import pytest
from taskflow.services import TaskService


@pytest.mark.requirement("REQ-1")
def test_add_creates_a_pending_task():
    task = TaskService().add("Buy milk")
    assert task.title == "Buy milk"
    assert task.status == "pending"


@pytest.mark.requirement("REQ-2")
def test_list_keeps_order():
    s = TaskService()
    s.add("a")
    s.add("b")
    assert [t.title for t in s.tasks] == ["a", "b"]


@pytest.mark.requirement("REQ-3")
def test_complete_marks_done():
    s = TaskService()
    s.add("a")
    assert s.complete(0).status == "done"
'''

TEST_FORMATTER = '''\
import pytest
from taskflow.services import OutputFormatter, TaskService


@pytest.mark.requirement("REQ-4")
def test_list_shows_the_title():
    s = TaskService()
    s.add("Buy milk", "2 litres")
    assert "Buy milk" in OutputFormatter().format_task_list(s.tasks)


@pytest.mark.requirement("REQ-4")
def test_list_shows_the_status_on_the_title_line():
    s = TaskService()
    s.add("Buy milk", "2 litres")
    output = OutputFormatter().format_task_list(s.tasks)
    print(output)
    assert "pending" in output.splitlines()[0]
'''

FILES = {"taskflow/__init__.py": "", "taskflow/services.py": SERVICES, "tests/__init__.py": "",
         "tests/test_service.py": TEST_SERVICE, "tests/test_formatter.py": TEST_FORMATTER}


@pytest.fixture
def app(tmp_path: Path) -> Path:
    root = tmp_path / "app"
    for path, text in FILES.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    return root


def snapshot(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8") for p in root.rglob("*.py")}


async def run(root: Path) -> TestReport:
    raw = await sandbox.run_tests(LOCAL, None, root)
    report = TestReport(runner="local-unsandboxed", cases=sandbox.parse_junit(raw.junit, snapshot(root)))
    return report


async def candidate(settings, app: Path, baseline: TestReport, files: dict[str, str], scope: str = "code",
                    targeted: set[str] | None = None):
    before_disk = snapshot(app)
    result = await rv.validate(settings, app, files, {p: before_disk[p] for p in files if p in before_disk}, before_disk,
                               baseline, 1, 1, {}, targeted or set(), scope=scope, status=LOCAL)
    assert snapshot(app) == before_disk                      # the project is never written
    return result


# --- stage 1: the baseline --------------------------------------------------------------------------------------

async def test_stage1_baseline_and_the_layout_hint(app):
    report = await run(app)
    outcomes = {c.name: c.outcome for c in report.cases}
    assert outcomes == {"test_add_creates_a_pending_task": "passed", "test_list_keeps_order": "passed",
                        "test_complete_marks_done": "failed", "test_list_shows_the_title": "passed",
                        "test_list_shows_the_status_on_the_title_line": "failed"}
    layout = next(c for c in report.cases if c.name == "test_list_shows_the_status_on_the_title_line")
    hint = failures.layout_hint(layout)
    assert "'pending' appears in the program's output" in hint            # present, on another line
    done = next(c for c in report.cases if c.name == "test_complete_marks_done")
    assert failures.layout_hint(done) == ""                                # a real defect gets no such hint
    analysis = failures.analyse(report, list(FILES))
    group = next(g for g in analysis.groups if layout.id in g.test_ids)
    assert group.hints and group.certainty == "possible"


# --- stage 2: a repair that makes things worse ----------------------------------------------------------------------

async def test_stage2_a_regressing_repair_is_detected_and_the_project_stays_unchanged(settings, app):
    baseline = await run(app)
    worse = SERVICES.replace("        self.tasks = []", "        self.tasks = []\n        self.broken.append(1)")
    result = await candidate(settings, app, baseline, {"taskflow/services.py": worse})
    assert result.outcome == "regression" and not result.safe
    assert len(result.delta.regressed) == 3 and "previously passing" in result.summary


# --- stage 3: a repair that removes a public class ------------------------------------------------------------------

async def test_stage3_removing_output_formatter_breaks_collection_and_is_rejected(settings, app):
    baseline = await run(app)
    removed = SERVICES.split("class OutputFormatter")[0]
    result = await candidate(settings, app, baseline, {"taskflow/services.py": removed})
    assert result.outcome == "collection_failed"
    assert any(i.kind == "removed_symbol" and i.symbol == "OutputFormatter" and i.blocking for i in result.issues)
    assert result.collection_errors and result.candidate_counts["collection_errors"] == 1
    # the original project still imports
    assert "class OutputFormatter" in (app / "taskflow/services.py").read_text()


async def test_a_collection_error_is_one_module_not_one_test(app):
    (app / "taskflow/services.py").write_text(SERVICES.split("class OutputFormatter")[0], encoding="utf-8")
    report = await run(app)
    analysis = failures.analyse(report, list(FILES), previous=(5, 3))
    s = analysis.summary
    assert s["collection_errors"] == 1 and s["total"] == 3                # 3 tests of the other module ran
    assert "Test collection failed" in analysis.headline and "collected 5 tests" in analysis.headline
    group = analysis.groups[0]
    assert group.key == "collection:missing-symbol:taskflow.services:OutputFormatter"
    roles = {l["role"]: l for l in group.locations}
    assert roles["observed"]["path"] == "tests/test_formatter.py"
    assert roles["expected_source"] == {"role": "expected_source", "path": "taskflow/services.py",
                                        "symbol": "OutputFormatter", "exists": True}
    states = failures.requirement_states(report, {}, ["REQ-4"], False, collection_failed=True)
    assert states["REQ-4"] == "blocked_infrastructure"                    # never "verified" or "untested"


async def test_a_syntax_error_is_caught_without_running(settings, app):
    baseline = await run(app)
    result = await candidate(settings, app, baseline, {"taskflow/services.py": SERVICES + "\ndef broken(:\n"})
    assert result.outcome == "collection_failed" and result.issues[0].kind == "syntax" and result.runner == ""


# --- stage 4: a targeted test correction ----------------------------------------------------------------------------

async def test_stage4_a_test_correction_is_validated_and_keeps_its_requirement(settings, app):
    baseline = await run(app)
    layout = next(c.id for c in baseline.cases if c.name == "test_list_shows_the_status_on_the_title_line")
    corrected = TEST_FORMATTER.replace('assert "pending" in output.splitlines()[0]',
                                       'assert "Status: pending" in output')
    result = await candidate(settings, app, baseline, {"tests/test_formatter.py": corrected}, scope="tests", targeted={layout})
    assert result.outcome == "improvement" and result.delta.fixed == [layout] and result.targeted_fixed == 1
    assert not [i for i in result.issues if i.blocking]


async def test_weakening_or_deleting_tests_is_never_an_improvement(settings, app):
    baseline = await run(app)
    deleted = TEST_FORMATTER.split('@pytest.mark.requirement("REQ-4")\ndef test_list_shows_the_status')[0]
    result = await candidate(settings, app, baseline, {"tests/test_formatter.py": deleted}, scope="tests")
    assert result.outcome == "regression" or result.outcome == "no_improvement"
    assert any(i.kind == "removed_test" for i in result.issues) and not result.safe
    unmarked = TEST_FORMATTER.replace('@pytest.mark.requirement("REQ-4")\ndef test_list_shows_the_title',
                                      'def test_list_shows_the_title')
    result = await candidate(settings, app, baseline, {"tests/test_formatter.py": unmarked}, scope="tests")
    assert any(i.kind == "weakened_test" and i.blocking for i in result.issues) and not result.safe


async def test_a_code_repair_may_not_edit_tests(settings, app):
    baseline = await run(app)
    result = await candidate(settings, app, baseline, {"tests/test_service.py": TEST_SERVICE.replace('"done"', '"pending"')},
                             scope="code")
    assert any(i.kind == "scope" for i in result.issues) and not result.safe


# --- stage 5: a valid code fix --------------------------------------------------------------------------------------

async def test_stage5_a_targeted_code_fix_is_a_validated_improvement(settings, app):
    baseline = await run(app)
    done = next(c.id for c in baseline.cases if c.name == "test_complete_marks_done")
    fixed = SERVICES.replace("        return self.tasks[index]          # defect: the status is never set to \"done\"",
                             "        self.tasks[index].status = \"done\"\n        return self.tasks[index]")
    result = await candidate(settings, app, baseline, {"taskflow/services.py": fixed}, targeted={done})
    assert result.outcome == "improvement" and result.delta.fixed == [done] and not result.delta.regressed
    assert result.candidate_hashes["taskflow/services.py"] == rv.sha(fixed)


async def test_without_a_comparable_baseline_the_result_is_not_called_an_improvement(settings, app):
    result = await candidate(settings, app, None, {"taskflow/services.py": SERVICES})
    assert result.outcome == "not_comparable" and not result.safe


async def test_without_a_sandbox_the_candidate_is_blocked_not_passed(settings, app):
    baseline = TestReport(runner="local-unsandboxed", cases=[TestCaseResult(id="t::a", name="a", outcome="failed")])
    result = await rv.validate(settings, app, {"taskflow/services.py": SERVICES}, {}, snapshot(app), baseline, 1, 1, {},
                               set(), status=sandbox.RunnerStatus("unavailable", False, "Docker is not running"))
    assert result.outcome == "blocked" and "unverified" in result.summary


# --- the workflow inside Wingman --------------------------------------------------------------------------------------

from test_lifecycle import app_file, orch, project_with_tests  # noqa: E402,F401
from test_workflow import run as run_job  # noqa: E402


async def _diagnosed(orch, monkeypatch, project, classification, path, content):
    from wingman.agents.tester import Tester

    async def fake(self, *a, **k):
        return Diagnosis(classification=classification, explanation="fake", suspect_files=[path], fix_summary="fake fix",
                         files=[GeneratedFile(path=path, content=content, elements=[])])

    monkeypatch.setattr(Tester, "diagnose", fake)
    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text().replace("def delete_task(self, task_id: int) -> None:",
                                                     "def delete_task(self, task_id: int) -> None:\n        raise RuntimeError('broken')"))
    await run_job(orch, project, lambda: orch.run_tests(project.id))
    await run_job(orch, project, lambda: orch.diagnose(project.id))
    return project.read("proposal", Proposal)


async def test_a_regressing_repair_cannot_be_applied_and_leaves_the_code_unchanged(orch, monkeypatch):
    project = await project_with_tests(orch)
    broken = "class X(:\n"
    proposal = await _diagnosed(orch, monkeypatch, project, "code_defect", "taskflow/services.py", broken)
    assert proposal.validation is not None and proposal.validation.outcome == "collection_failed"
    before = app_file(project, "taskflow/services.py").read_text()
    assert orch._repair_blocker(project, proposal, None)
    await run_job(orch, project, lambda: orch.apply_proposal(project.id))
    assert app_file(project, "taskflow/services.py").read_text() == before
    assert not project.read("proposal", Proposal).applied
    assert "Not applied" in project.chat()[-1]["text"]


async def test_a_code_repair_that_edits_tests_drops_the_test_file(orch, monkeypatch):
    project = await project_with_tests(orch)
    tests = sorted(p.relative_to(app_file(project, ".")).as_posix() for p in app_file(project, "tests").rglob("test_*.py"))
    proposal = await _diagnosed(orch, monkeypatch, project, "code_defect", tests[0], "def test_x():\n    assert True\n")
    assert proposal.files == {} and proposal.dropped == [tests[0]]


async def test_a_validated_repair_applies_and_can_be_restored(orch, monkeypatch):
    project = await project_with_tests(orch)
    original = app_file(project, "taskflow/services.py").read_text()
    proposal = await _diagnosed(orch, monkeypatch, project, "code_defect", "taskflow/services.py", original)
    assert proposal.validation.outcome == "improvement", proposal.validation.summary
    await run_job(orch, project, lambda: orch.apply_proposal(project.id))
    applied = project.read("proposal", Proposal)
    assert applied.applied and applied.status == "applied" and applied.before["taskflow/services.py"] != original
    assert app_file(project, "taskflow/services.py").read_text() == original
    history = orch.repair_history(project)
    assert history[0]["id"] == applied.id and history[0]["validation"]["outcome"] == "improvement"
    await run_job(orch, project, lambda: orch.restore_repair(project.id, applied.id))
    assert "raise RuntimeError('broken')" in app_file(project, "taskflow/services.py").read_text()
    assert project.meta().phases["tests"].status == "stale"


async def test_a_restore_refuses_to_overwrite_newer_work(orch, monkeypatch):
    project = await project_with_tests(orch)
    original = app_file(project, "taskflow/services.py").read_text()
    await _diagnosed(orch, monkeypatch, project, "code_defect", "taskflow/services.py", original)
    await run_job(orch, project, lambda: orch.apply_proposal(project.id))
    applied = project.read("proposal", Proposal)
    app_file(project, "taskflow/services.py").write_text(original + "\n# newer work\n")
    await run_job(orch, project, lambda: orch.restore_repair(project.id, applied.id))
    assert app_file(project, "taskflow/services.py").read_text().endswith("# newer work\n")
    assert "Not restored" in project.chat()[-1]["text"]


async def test_a_proposal_for_files_that_changed_since_cannot_be_applied(orch, monkeypatch):
    project = await project_with_tests(orch)
    original = app_file(project, "taskflow/services.py").read_text()
    proposal = await _diagnosed(orch, monkeypatch, project, "code_defect", "taskflow/services.py", original)
    app_file(project, "taskflow/services.py").write_text(original + "\n# edited meanwhile\n")
    assert "changed after this repair was proposed" in orch._repair_blocker(project, proposal, "override")
