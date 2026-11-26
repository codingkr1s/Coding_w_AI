"""P4-P7 end to end on the mock LLM.

What is mocked: every LLM answer (canned TaskFlow project from llm/fixtures/taskflow).
What is real: the guarded file writer, AST conformance and drift detection, the trace graph, change history,
test execution (pytest in a temporary copy, `local-unsandboxed` runner explicitly enabled for the test),
and the deployment file generation / static checks.
"""

from pathlib import Path

import pytest

from wingman.llm.mock_provider import FIXTURES
from wingman.models.code import CodeManifest, DeployReport, DriftReport, Proposal, TestReport
from wingman.models.design import DesignModel
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools.plantuml import PlantUMLRenderer

from test_workflow import project_with_design, run  # noqa: F401  (shared helpers)


@pytest.fixture
def orch(settings, router):
    settings.allow_unsandboxed = True  # the test machine may have no Docker; the report records the runner used
    renderer = PlantUMLRenderer(settings.plantuml_url, public_fallback=False)
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router, renderer)


async def project_with_code(orch):
    project = await project_with_design(orch)
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    await run(orch, project, lambda: orch.generate_code(project.id))
    return project


async def project_with_tests(orch):
    project = await project_with_code(orch)
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    await run(orch, project, lambda: orch.generate_tests(project.id))
    await run(orch, project, lambda: orch.run_tests(project.id))
    return project


def app_file(project, rel):
    return project.dir / "app" / rel


# --- P4 ------------------------------------------------------------------------------------------

async def test_code_is_generated_from_the_approved_design_and_matches_it(orch):
    project = await project_with_code(orch)
    manifest = project.read("code", CodeManifest)
    paths = {f.path for f in manifest.files}
    assert {"taskflow/models.py", "taskflow/repositories.py", "taskflow/services.py", "taskflow/controllers.py",
            "taskflow/main.py", "requirements.txt"} <= paths
    assert manifest.module_map["TaskService"] == "taskflow/services.py"
    assert not [d for d in manifest.deviations if d.severity == "error"]
    assert project.meta().phases["code"].status == "review"
    assert project.meta().basis["code"] == project.meta().versions["design"]
    # every file's recorded hash is the hash of what is on disk
    from wingman.tools.codewriter import sha
    assert all(sha(app_file(project, f.path).read_text()) == f.sha256 for f in manifest.files)


async def test_code_generation_requires_an_approved_design(orch):
    project = await project_with_design(orch)  # design is in review, not approved
    await run(orch, project, lambda: orch.generate_code(project.id))
    assert not project.exists("code")
    assert "not approved" in project.chat()[-1]["text"]


async def test_hand_edits_are_never_silently_overwritten(orch):
    project = await project_with_code(orch)
    path = app_file(project, "taskflow/services.py")
    path.write_text(path.read_text() + "\n# my own note\n")
    await run(orch, project, lambda: orch.generate_code(project.id))
    assert "# my own note" in path.read_text()
    assert "taskflow/services.py" in project.read("code", CodeManifest).conflicts
    await run(orch, project, lambda: orch.generate_code(project.id, overwrite=True))
    assert "# my own note" not in path.read_text()


async def test_code_approval_is_blocked_by_design_deviations_unless_overridden(orch):
    project = await project_with_code(orch)
    manifest = project.read("code", CodeManifest)
    from wingman.models.code import Deviation
    manifest.deviations.append(Deviation(element="class:X", severity="error", message="missing"))
    project.write("code", manifest, agent="test", summary="inject deviation")
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    assert project.meta().phases["code"].status == "review"
    await run(orch, project, lambda: orch.approve(project.id, "code", "accepted for the demo"))
    assert project.meta().phases["code"].status == "approved"
    assert any(c["kind"] == "override" for c in project._read_jsonl("changes.jsonl"))


async def test_trace_links_requirements_to_uml_to_code_and_tests(orch):
    project = await project_with_tests(orch)
    trace = orch.trace_of(project)
    row = next(r for r in trace["matrix"] if r["id"] == "REQ-4")
    assert "taskflow/services.py" in row["code"] and any("test_complete" in t for t in row["tests"])
    edges = {(e["source"], e["target"], e["kind"]) for e in trace["edges"]}
    assert ("code:TaskService", "class:TaskService", "implements") in edges
    assert ("code:TaskService.complete_task", "REQ-4", "implements") in edges


# --- P5 ------------------------------------------------------------------------------------------

async def test_tests_are_derived_from_requirements_executed_and_green(orch):
    project = await project_with_tests(orch)
    report = project.read("testrun", TestReport)
    assert report.runner in ("docker", "local-unsandboxed")
    assert report.ok, report.output_tail
    assert report.counts["failed"] == 0 and report.counts["passed"] >= 10
    assert report.uncovered == []                     # every functional requirement has a test
    assert report.coverage["REQ-2"]["passed"] >= 2    # markers link results back to requirements
    assert project.meta().phases["tests"].status == "review"


async def test_mutation_is_detected_diagnosed_fixed_and_rerun_green(orch):
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    good = services.read_text()
    # deliberate defect: empty titles are no longer rejected
    services.write_text(good.replace('if not title:\n            raise ValueError("The title must not be empty.")', "pass"))
    assert services.read_text() != good

    await run(orch, project, lambda: orch.run_tests(project.id))
    broken = project.read("testrun", TestReport)
    assert not broken.ok and broken.counts["failed"] >= 1
    assert any("REQ-2" in c.requirement_ids and c.outcome == "failed" for c in broken.cases)
    assert project.meta().phases["tests"].status == "failed"

    await run(orch, project, lambda: orch.diagnose(project.id))
    proposal = project.read("proposal", Proposal)
    assert proposal.classification == "code_defect" and "taskflow/services.py" in proposal.files
    assert "ValueError" in proposal.diffs["taskflow/services.py"]
    # nothing is applied before the developer agrees:
    assert "pass" in services.read_text()

    await run(orch, project, lambda: orch.apply_proposal(project.id))
    fixed = project.read("testrun", TestReport)
    assert fixed.ok and fixed.attempt == 2
    assert services.read_text() == good
    assert project.meta().repair_attempts == 0
    assert any(c["kind"] == "test_fix" for c in project._read_jsonl("changes.jsonl"))


async def test_tests_report_unavailable_instead_of_faking_success_without_a_sandbox(orch, settings, monkeypatch):
    project = await project_with_code(orch)
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    await run(orch, project, lambda: orch.generate_tests(project.id))
    settings.allow_unsandboxed = False

    async def no_docker(image):
        from wingman.tools.sandbox import RunnerStatus
        return RunnerStatus("unavailable", False, "Docker is not installed.")

    monkeypatch.setattr("wingman.tools.sandbox.docker_status", no_docker)
    await run(orch, project, lambda: orch.run_tests(project.id))
    report = project.read("testrun", TestReport)
    assert report.runner == "unavailable" and not report.ok and report.cases == []
    assert project.meta().phases["tests"].status == "blocked"


# --- P6 ------------------------------------------------------------------------------------------

async def test_deployment_files_are_generated_and_statically_checked(orch):
    project = await project_with_tests(orch)
    await run(orch, project, lambda: orch.approve(project.id, "tests"))
    await run(orch, project, lambda: orch.generate_deploy(project.id))
    report = project.read("deploy", DeployReport)
    assert {"Dockerfile", "docker-compose.yml", ".env.example", "run.sh", "run.ps1"} <= set(report.files)
    assert all(c.status == "passed" for c in report.checks), [c for c in report.checks if c.status != "passed"]
    dockerfile = app_file(project, "Dockerfile").read_text()
    assert "USER app" in dockerfile and "taskflow.main:app" in dockerfile and "ENV TASKFLOW_DB=/data/taskflow.db" in dockerfile
    assert not report.verified                         # nothing was built yet: no claim of success
    assert project.meta().phases["deploy"].status == "review"


async def test_deploy_requires_approved_tests(orch):
    project = await project_with_tests(orch)
    await run(orch, project, lambda: orch.generate_deploy(project.id))
    assert not project.exists("deploy")


# --- P7 ------------------------------------------------------------------------------------------

async def test_fresh_code_has_no_structural_drift(orch):
    project = await project_with_code(orch)
    drift = project.read("drift", DriftReport)
    assert not [i for i in drift.items if i.severity != "info"], drift.items
    assert project.meta().phases["maintenance"].status != "review"


async def test_manual_code_change_is_detected_and_design_is_updated_from_code(orch):
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    code = services.read_text()
    services.write_text(code.replace("    def delete_task(self, task_id: int) -> None:",
                                     "    def archive_task(self, task_id: int) -> None:\n        self.complete_task(task_id)\n\n"
                                     "    def delete_task(self, task_id: int) -> None:"))
    await run(orch, project, lambda: orch.scan_drift(project.id))
    drift = project.read("drift", DriftReport)
    assert [i.element for i in drift.items if i.kind == "extra_method"] == ["TaskService.archive_task"]
    assert drift.edited_files == ["taskflow/services.py"]
    assert project.meta().phases["maintenance"].status == "review"

    await run(orch, project, lambda: orch.reconcile(project.id, "code_to_design", ["TaskService.archive_task"]))
    design = project.read("design", DesignModel)
    service = next(c for c in design.classes if c.name == "TaskService")
    assert "archive_task" in [m.name for m in service.methods]
    assert services.read_text() != code                                  # the code was not touched
    assert project.meta().phases["design"].status == "review"            # design must be re-approved
    # Decision (quality audit round 2): code -> design approves nothing; the code waits for the design's approval
    assert project.meta().phases["code"].status == "review"
    drift = project.read("drift", DriftReport)
    assert not [i for i in drift.items if i.severity != "info" and i.kind != "file_edited"]
    change = [c for c in project._read_jsonl("changes.jsonl") if c["kind"] == "code_to_design"][-1]
    assert "TaskService.archive_task" in change["after"]["design"] and "TaskService.archive_task" not in change["before"]["design"]
    assert "TaskService.archive_task" in change["after"]["code"]


async def test_design_is_authoritative_when_the_developer_chooses_design_to_code(orch):
    project = await project_with_tests(orch)
    # take a method away from the design: the code still has it -> "extra_method" in the code
    design = project.read("design", DesignModel)
    next(c for c in design.classes if c.name == "TaskService").methods.pop()
    project.write("design", design, agent="developer", summary="remove delete_task from the design")
    await run(orch, project, lambda: orch.scan_drift(project.id))
    drift = project.read("drift", DriftReport)
    assert any(i.kind == "extra_method" and i.element == "TaskService.delete_task" for i in drift.items)


async def test_change_request_shows_impact_before_propagating(orch):
    project = await project_with_tests(orch)
    from wingman.models.requirements import RequirementsDoc
    await run(orch, project, lambda: orch.change_request(project.id, "Tasks should also have a priority"))
    notice = next(m for m in reversed(project.chat()) if m["payload"].get("impact"))
    impact = notice["payload"]["impact"]
    assert impact["new_requirements"] == ["REQ-11"]    # a new requirement touches no existing artefact yet
    assert project.meta().phases["design"].status == "stale"
    assert project.meta().phases["code"].status == "stale"
    assert project.meta().phases["tests"].status == "stale"
    assert any(c["kind"] == "requirement_change" for c in project._read_jsonl("changes.jsonl"))
    assert project.read("requirements", RequirementsDoc)

    # re-approving the changed requirements and design must NOT reset the existing code to "ready to generate"
    await run(orch, project, lambda: orch.approve(project.id, "requirements"))
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    assert project.meta().phases["code"].status == "stale"
    # the next step is one tracked, focused code update (docs/WORKFLOW_RELIABILITY_FIXES.md), not "regenerate"
    pending = [p for p in orch.list_changes(project) if p.source == "design_approval"]
    assert len(pending) == 1 and pending[0].id in project.meta().phases["code"].note


async def test_impact_of_an_existing_requirement_reaches_design_code_and_tests(orch):
    project = await project_with_tests(orch)
    result = orch.impact_of(project, ["REQ-4"])
    assert {"use-case", "class", "code", "test", "file"} <= set(result["affected"])
    assert any(i["id"] == "code:TaskService.complete_task" for i in result["affected"]["code"])
    assert all(i["id"] != "REQ-5" for items in result["affected"].values() for i in items)  # no hop through other requirements


def test_impact_distinguishes_direct_from_inferred(orch):
    from wingman.tools.codetrace import impact
    trace = {"nodes": [{"id": i, "type": t, "label": i} for i, t in
                       [("REQ-1", "requirement"), ("UC-1", "use-case"), ("class:A", "class"), ("code:A", "code")]],
             "edges": [{"source": "UC-1", "target": "REQ-1", "kind": "realizes"},
                       {"source": "class:A", "target": "UC-1", "kind": "x"},
                       {"source": "code:A", "target": "class:A", "kind": "implements"}]}
    result = impact(trace, ["REQ-1"])
    relations = {i["id"]: i["relation"] for items in result["affected"].values() for i in items}
    assert relations == {"UC-1": "direct", "class:A": "inferred", "code:A": "inferred"}


async def test_interrupted_job_is_reported_after_restart(orch):
    project = orch.store.create("Crash", "A project whose job was interrupted by a restart.")
    meta = project.meta()
    meta.job = {"label": "generating code", "phase": "code"}
    meta.phases["code"].status = "active"
    project.save_meta(meta)
    orch.recover_interrupted()
    meta = project.meta()
    assert meta.job is None and meta.phases["code"].status == "failed"
    assert "interrupted" in project.chat()[-1]["text"]


# --- regressions found during the validation pass ------------------------------------------------------

async def test_chat_approval_never_approves_and_names_the_waiting_phase(orch):
    project = await project_with_code(orch)           # design approved, code waiting for review
    await run(orch, project, lambda: orch.developer_message(project.id, "looks good, approve"))
    assert project.meta().phases["code"].status == "review"     # only the phase's own control approves
    assert "Approve code" in project.chat()[-1]["text"]


async def test_hand_edit_of_approved_code_returns_it_to_review_until_reconciled(orch):
    project = await project_with_tests(orch)
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    assert project.meta().phases["code"].status == "approved"
    services = (project.dir / "app" / "taskflow" / "services.py").read_text()
    orch.save_code_file(project.id, "taskflow/services.py", services.replace(
        "    def delete_task(self, task_id: int) -> None:",
        "    def count_tasks(self) -> int:\n        return len(self.list_tasks(None))\n\n    def delete_task(self, task_id: int) -> None:"))
    assert project.meta().phases["code"].status == "review"
    assert project.meta().phases["tests"].status == "stale"
    await run(orch, project, lambda: orch.reconcile(project.id, "code_to_design"))
    # Decision (quality audit round 2): nothing is approved automatically; the design, then the code, are approved
    assert project.meta().phases["code"].status == "review" and project.meta().phases["design"].status == "review"
    await run(orch, project, lambda: orch.approve(project.id, "design", "reviewed the design taken from the code"))
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    assert project.meta().phases["code"].status == "approved"


async def test_design_to_code_applies_the_developers_proposal_and_leaves_the_rest_untouched(orch, monkeypatch):
    from wingman.agents.developer import Developer
    from wingman.models.code import GeneratedFile, ModuleOutput
    from wingman.models.design import Method

    project = await project_with_tests(orch)
    design = project.read("design", DesignModel)
    service = next(c for c in design.classes if c.name == "TaskService")
    service.methods.append(Method(name="count_tasks", parameters=[], returns="int", description="Number of tasks.",
                                  requirement_ids=["REQ-3"]))
    project.write("design", design, agent="architect", summary="add count_tasks")
    models_before = (project.dir / "app" / "taskflow" / "models.py").read_text()

    async def fake_revise(self, design, requirements, files, instruction, class_names):
        path, text = next(iter(files.items()))
        assert path == "taskflow/services.py" and "count_tasks" in instruction
        new = text.replace("    def delete_task(self, task_id: int) -> None:",
                           "    def count_tasks(self) -> int:\n        return len(self.list_tasks(None))\n\n"
                           "    def delete_task(self, task_id: int) -> None:")
        return ModuleOutput(files=[GeneratedFile(path=path, content=new, elements=[])], deviations=[])

    monkeypatch.setattr(Developer, "revise", fake_revise)
    await run(orch, project, lambda: orch.reconcile(project.id, "design_to_code"))
    proposal = project.read("proposal", Proposal)
    assert list(proposal.files) == ["taskflow/services.py"] and "+    def count_tasks" in proposal.diffs["taskflow/services.py"]
    assert "count_tasks" not in (project.dir / "app" / "taskflow" / "services.py").read_text()   # not applied yet

    await run(orch, project, lambda: orch.apply_proposal(project.id))
    assert "def count_tasks" in (project.dir / "app" / "taskflow" / "services.py").read_text()
    assert (project.dir / "app" / "taskflow" / "models.py").read_text() == models_before
    drift = project.read("drift", DriftReport)
    assert not [i for i in drift.items if i.severity != "info" and i.kind != "file_edited"]
    assert project.meta().phases["tests"].status == "stale"
    assert "code matches the design again" in project.chat()[-1]["text"]
    assert any(c["kind"] == "sync_code" for c in project._read_jsonl("changes.jsonl"))


async def test_empty_developer_proposal_is_reported_not_presented_as_a_result(orch):
    project = await project_with_tests(orch)
    design = project.read("design", DesignModel)
    next(c for c in design.classes if c.name == "TaskService").methods.pop()   # code now has an undesigned method
    project.write("design", design, agent="architect", summary="remove a method")
    await run(orch, project, lambda: orch.reconcile(project.id, "design_to_code"))   # mock Developer returns no files
    last = project.chat()[-1]
    assert last["kind"] == "error" and "no file changes" in last["text"]
