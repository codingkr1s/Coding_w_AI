"""Regression tests for the second audit round (docs/quality-audit/REPORT.md, section H): crash-consistent storage,
restore semantics, Code -> Design without automatic approval, and the remaining LLM-layer findings. Mock LLM only."""

from __future__ import annotations

import time

import pytest

from wingman.agents import base
from wingman.agents.developer import Developer
from wingman.agents.tester import Tester
from wingman.llm.fallback import FallbackConsentRequired
from wingman.llm.schema import strict_schema
from wingman.models.code import CodeManifest, Diagnosis, GeneratedFile, ModuleOutput, TestFile, TestSuite
from wingman.models.design import DesignModel
from wingman.models.requirements import RequirementsDoc
from wingman.models.requirements_ai import RequirementSuggestionOut
from wingman.tools import registry

from test_api import client  # noqa: F401
from test_lifecycle import app_file, orch, project_with_code, project_with_tests  # noqa: F401
from test_workflow import project_with_design, run

SERVICES = "taskflow/services.py"


def add_method(project, name="count_tasks"):
    path = app_file(project, SERVICES)
    path.write_text(path.read_text().replace("    def delete_task(self, task_id: int) -> None:",
                                             f"    def {name}(self) -> int:\n        return 0\n\n    def delete_task(self, task_id: int) -> None:"))


# --- crash-consistent storage (open finding Arch F9) --------------------------------------------------------------------

async def test_r01_a_write_interrupted_before_the_artefact_is_discarded(orch):
    project = await project_with_design(orch)
    version = project.meta().versions["requirements"]
    live = (project.dir / "docs/requirements.json").read_text()
    orphan = project.internal / "history" / "requirements" / f"{version + 1:04d}.json"
    orphan.write_text(live.replace("REQ-1", "REQ-X"))                 # snapshot written, crash before the live file
    assert "discarded" in project.repair_versions()[0]
    assert not orphan.exists() and project.meta().versions["requirements"] == version
    assert (project.dir / "docs/requirements.json").read_text() == live


async def test_r02_a_write_interrupted_before_the_version_number_is_completed(orch, monkeypatch):
    project = await project_with_design(orch)
    version = project.meta().versions["requirements"]
    doc = project.read("requirements", RequirementsDoc)
    doc.summary = "changed right before the crash"
    original = type(project).save_meta

    def crash(self, meta):
        raise RuntimeError("process died")

    monkeypatch.setattr(type(project), "save_meta", crash)
    with pytest.raises(RuntimeError):
        project.write("requirements", doc, agent="developer", summary="edit")
    monkeypatch.setattr(type(project), "save_meta", original)
    assert project.meta().versions["requirements"] == version        # the crash left the old number...
    assert "completed" in project.repair_versions()[0]                # ...and recovery completes the write
    assert project.meta().versions["requirements"] == version + 1
    assert project.version("requirements", version + 1, RequirementsDoc).summary == "changed right before the crash"


async def test_r03_live_content_without_a_version_is_kept_as_a_new_version(orch):
    project = await project_with_design(orch)
    version = project.meta().versions["requirements"]
    doc = project.read("requirements", RequirementsDoc)
    doc.summary = "written by an older build without a version"
    (project.dir / "docs/requirements.json").write_text(doc.model_dump_json(indent=2))
    assert "recorded unversioned" in project.repair_versions()[0]
    assert project.version("requirements", version + 1, RequirementsDoc).summary.startswith("written by an older build")
    assert project.repair_versions() == []                           # idempotent


async def test_r04_the_code_manifest_history_matches_what_is_live(orch):
    project = await project_with_code(orch)                          # generation amends the manifest after the start check
    live = project.read("code", CodeManifest)
    assert project.version("code", project.meta().versions["code"], CodeManifest) == live


async def test_r05_after_an_interrupted_job_stale_markings_are_derived_again(orch):
    project = await project_with_tests(orch)
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    doc = project.read("requirements", RequirementsDoc)
    doc.requirements[0].title += " (edited)"
    project.write("requirements", doc, agent="developer", summary="edit")   # the job died before marking the design
    add_method(project)                                                     # and the code moved after the test run
    meta = project.meta()
    meta.job = {"label": "editing", "phase": "", "op": "x"}
    project.save_meta(meta)
    orch.recover_interrupted()
    phases = project.meta().phases
    assert phases["design"].status == "stale" and phases["tests"].status == "stale"
    assert project.meta().job is None


# --- approvals and restore (Arch F10, CS F5, CS F6, CS F8, TS F11) --------------------------------------------------

async def test_r06_new_test_files_keep_the_code_approval(orch):
    project = await project_with_tests(orch)
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    meta = project.meta()
    assert meta.approved_versions["code"] == meta.versions["code"]
    await run(orch, project, lambda: orch.generate_tests(project.id, overwrite=True))
    meta = project.meta()
    assert meta.phases["code"].status == "approved" and meta.approved_versions["code"] == meta.versions["code"]


def gate_two(monkeypatch):
    async def revise(self, design, requirements, files, instruction, classes, toolbox=None):
        path = next(iter(files))
        return ModuleOutput(files=[GeneratedFile(path=path, content=files[path] + "\n# change\n", elements=[])], deviations=[])

    monkeypatch.setattr(Developer, "revise", revise)


async def test_r07_restoring_a_change_resets_a_design_approval_it_wrote(orch):
    project = await project_with_design(orch)                        # design in review: not approved before the change
    assert project.meta().phases["design"].status == "review"
    await run(orch, project, lambda: orch.approve(project.id, "design"))
    approved = project.meta().approved_versions["design"]
    meta = project.meta()
    meta.approved_versions["design"] = 0                             # a design that was never approved
    project.save_meta(meta)
    orch._phase(project, "design", "review", "")
    plan = orch.create_change(project.id, "design", "Introduce a TaskRepository interface between service and storage.")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    assert project.meta().approved_versions["design"] > approved
    await run(orch, project, lambda: orch.restore_change(project.id, plan.id))
    assert project.meta().approved_versions["design"] == 0 and project.meta().phases["design"].status == "review"


async def test_r08_restoring_an_unverified_change_keeps_other_manifest_entries(orch, monkeypatch):
    project = await project_with_tests(orch)
    gate_two(monkeypatch)
    plan = orch.create_change(project.id, "requirement", "Tasks get a priority (low, medium, high).")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    stored = orch.get_change(project, plan.id)
    stored.verification = None                                      # e.g. a plan whose verification never ran
    orch._save_plan(project, stored)
    touched = {c.path for c in stored.written_changes}
    other = next(f for f in project.read("code", CodeManifest).files if f.kind == "source" and f.path not in touched)
    path = app_file(project, other.path)
    path.write_text(path.read_text() + "\n# later, unrelated change\n")
    manifest = project.read("code", CodeManifest)
    from wingman.tools.codewriter import sha
    entry = next(f for f in manifest.files if f.path == other.path)
    entry.sha256 = sha(path.read_text())
    project.write("code", manifest, agent="maintainer", summary="unrelated change")
    await run(orch, project, lambda: orch.restore_change(project.id, plan.id))
    restored = {f.path: f for f in project.read("code", CodeManifest).files}
    assert restored[other.path].sha256 == entry.sha256                 # the unrelated record survived the restore


async def test_r09_r10_change_tests_are_written_once_and_survive_a_suite_regeneration(orch, monkeypatch):
    project = await project_with_tests(orch)
    gate_two(monkeypatch)
    calls = []

    async def tests_for(self, design, requirements, entry, target_ids, module_path):
        calls.append(module_path)
        return TestSuite(files=[TestFile(path="tests/test_priority_rules.py", content=(
            'import pytest\n\n\n@pytest.mark.requirement("REQ-11")\ndef test_priority_exists():\n    assert True\n'))], notes="")

    monkeypatch.setattr(Tester, "write_tests_for", tests_for)
    plan = orch.create_change(project.id, "requirement", "Tasks get a priority (low, medium, high).")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    assert len(calls) == 1 and orch.get_change(project, plan.id).tests_written

    async def diagnose(self, *a, **k):
        return Diagnosis(classification="code_defect", explanation="x", suspect_files=[SERVICES], fix_summary="x",
                         files=[GeneratedFile(path=SERVICES, content=app_file(project, SERVICES).read_text() + "\n# fix\n",
                                              elements=[])])

    monkeypatch.setattr(Tester, "diagnose", diagnose)
    if orch.get_change(project, plan.id).status == "verification_failed":
        await run(orch, project, lambda: orch.repair_change(project.id, plan.id))
        await run(orch, project, lambda: orch.approve_change_code(project.id, plan.id))
    assert len(calls) == 1                                           # the repair did not rewrite the change's tests
    fates = orch._test_fates(project, project.read("code", CodeManifest))
    assert fates.get("tests/test_priority_rules.py") == "change_test"   # kept when the suite is regenerated


# --- Code -> Design never approves (user decision) ------------------------------------------------------------------

async def test_r11_code_to_design_in_maintenance_approves_nothing_and_costs_no_ai(orch, monkeypatch):
    project = await project_with_code(orch)
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    add_method(project)
    asked = []
    original = base.Agent.ask

    async def spy(self, task, *a, **k):
        asked.append(task)
        return await original(self, task, *a, **k)

    monkeypatch.setattr(base.Agent, "ask", spy)
    approved_design = project.meta().approved_versions["design"]
    await run(orch, project, lambda: orch.reconcile(project.id, "code_to_design"))
    meta = project.meta()
    assert asked == []                                               # deterministic, as the UI says
    assert meta.versions["design"] == approved_design + 1 and meta.approved_versions["design"] == approved_design
    assert meta.phases["design"].status == "review" and meta.phases["code"].status == "review"
    assert orch.alignment_of(project)["code_state"] == "design_from_code"
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    assert project.meta().phases["code"].status == "review"           # the code waits for the design
    await run(orch, project, lambda: orch.generate_tests(project.id))
    assert "not approved yet" in project.chat()[-1]["text"]          # dependent phases do not proceed
    await run(orch, project, lambda: orch.approve(project.id, "design", "reviewed"))
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    assert project.meta().phases["code"].status == "approved" and orch.alignment_of(project)["code_state"] == "current"


async def test_r12_code_to_design_in_the_change_studio_approves_nothing(orch):
    project = await project_with_code(orch)
    add_method(project)
    approved_design = project.meta().approved_versions["design"]
    plan = orch.create_change(project.id, "code", "Reconcile my hand edits with the design.")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id, "code_to_design"))
    plan = orch.get_change(project, plan.id)
    meta = project.meta()
    assert meta.approved_versions["design"] == approved_design and meta.phases["design"].status == "review"
    assert any("waits for your review and approval" in s.detail for s in plan.steps)


async def test_r12b_nothing_to_take_over_records_no_design(orch):
    project = await project_with_code(orch)
    path = app_file(project, SERVICES)
    path.write_text(path.read_text() + "\n# only a comment\n")
    plan = orch.create_change(project.id, "code", "Reconcile my hand edits with the design.")
    await orch.join(project.id)
    version = project.meta().versions["design"]
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id, "code_to_design"))
    plan = orch.get_change(project, plan.id)
    assert project.meta().versions["design"] == version and not any("(from code)" in a for a in plan.applied)


async def test_r13_accepted_supporting_symbols_are_not_added_to_the_design(orch):
    project = await project_with_code(orch)
    path = app_file(project, SERVICES)
    path.write_text(path.read_text() + "\n\nclass RowFormatter:\n    def render(self, task) -> str:\n        return str(task)\n")
    add_method(project)
    manifest = project.read("code", CodeManifest)
    manifest.known_extras = sorted(set(manifest.known_extras) | {"class:RowFormatter"})
    project.put("code", manifest)                                    # (put: the test runs against older builds too)
    await run(orch, project, lambda: orch.reconcile(project.id, "code_to_design"))
    design = project.read("design", DesignModel)
    assert "RowFormatter" not in {c.name for c in design.classes}    # accepted at generation: not taken into the design
    assert "count_tasks" in design.model_dump_json()                 # the real hand edit is taken over


# --- LLM layer (F2, F8, F11, F12) and the unused direct-write endpoint ---------------------------------------------

async def test_r14_a_targeted_code_change_stays_in_its_modules(orch, monkeypatch):
    project = await project_with_tests(orch)

    async def revise(self, design, requirements, files, instruction, classes, toolbox=None):
        path = next(iter(files))
        return ModuleOutput(files=[GeneratedFile(path=path, content=files[path] + "\n# change\n", elements=[]),
                                   GeneratedFile(path="tests/test_models.py", content="# rewritten\n", elements=[]),
                                   GeneratedFile(path="requirements.txt", content="evil\n", elements=[])], deviations=[])

    monkeypatch.setattr(Developer, "revise", revise)
    plan = orch.create_change(project.id, "requirement", "Tasks get a priority (low, medium, high).")
    await orch.join(project.id)
    await run(orch, project, lambda: orch.approve_change(project.id, plan.id))
    plan = orch.get_change(project, plan.id)
    paths = {c.path for c in plan.code_changes}
    assert "tests/test_models.py" not in paths and "requirements.txt" not in paths and paths
    assert any("outside the requested modules" in r for r in plan.risks)


async def test_r15_a_fallback_offer_is_never_swallowed_by_an_investigation(orch, monkeypatch):
    project = await project_with_code(orch)

    async def ask(self, task, *a, **k):
        raise FallbackConsentRequired("primary failed: no valid ToolChoice after 3 attempts", {"model": "g:flash"})

    monkeypatch.setattr(base.Agent, "ask", ask)
    tester = Tester(orch._context(project))
    with pytest.raises(FallbackConsentRequired):
        await tester.investigate("why", orch._toolbox(project, "tester"))


def test_r16_field_descriptions_next_to_a_reference_reach_the_model():
    schema = strict_schema(RequirementSuggestionOut)
    assert schema["properties"]["requirement"].get("description")


def test_r17_a_hanging_tool_does_not_block_later_tools(monkeypatch):
    monkeypatch.setattr(registry, "TOOL_TIMEOUT_S", 0.3)

    def slow(ctx, args):
        time.sleep(2)
        return "late"

    for _ in range(3):
        with pytest.raises(registry.FutureTimeout):
            registry._with_timeout(slow, None, None)
    started = time.monotonic()
    assert registry._with_timeout(lambda c, a: "fast", None, None) == "fast"
    assert time.monotonic() - started < 0.3


async def test_r18_the_maintenance_change_endpoint_opens_a_tracked_change(client):
    pid = (await client.post("/api/projects", json={"name": "Notes", "description": "A small notes app for the command line."})).json()["id"]
    await client.app.state.orchestrator.join(pid)
    await client.post(f"/api/projects/{pid}/answers", json={"answers": []})
    await client.app.state.orchestrator.join(pid)
    orch = client.app.state.orchestrator
    project = orch.store.get(pid)
    version = project.meta().versions["requirements"]
    r = await client.post(f"/api/projects/{pid}/maintenance/change", json={"text": "Notes get tags."})
    await orch.join(pid)
    assert r.status_code == 202 and r.json()["change_id"].startswith("CH-")
    assert project.meta().versions["requirements"] == version        # nothing was written directly


async def test_r19_code_that_was_stale_waits_for_approval_after_code_to_design(orch):
    # found by the lifecycle browser check: stale code stayed stale after it became the source of the design, and
    # "approve code" was refused with "built from design v3, the approved design is v3"
    project = await project_with_code(orch)
    orch._phase(project, "code", "stale", "The design changed")
    add_method(project)
    await run(orch, project, lambda: orch.reconcile(project.id, "code_to_design"))
    assert project.meta().phases["code"].status == "review"
    await run(orch, project, lambda: orch.approve(project.id, "design", "reviewed"))
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    assert project.meta().phases["code"].status == "approved"


async def test_r20_an_in_place_amended_manifest_keeps_its_version_and_approval(orch):
    # integration finding: older builds amended the code manifest in place (start check), so live and the v-snapshot
    # differed; startup recovery recorded that as a NEW version and the code approval pointed at an older one
    project = await project_with_code(orch)
    await run(orch, project, lambda: orch.approve(project.id, "code"))
    version = project.meta().versions["code"]
    manifest = project.read("code", CodeManifest)
    manifest.known_extras = [*manifest.known_extras, "class:StartCheckNote"]   # metadata only; files unchanged
    (project.dir / "code/manifest.json").write_text(manifest.model_dump_json(indent=2))
    assert "aligned" in project.repair_versions()[0]
    meta = project.meta()
    assert meta.versions["code"] == version and meta.approved_versions["code"] == version
    assert project.version("code", version, CodeManifest) == project.read("code", CodeManifest)
    assert project.repair_versions() == []
