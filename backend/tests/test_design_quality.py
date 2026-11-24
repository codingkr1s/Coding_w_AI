"""Design quality: root-cause grouping, deterministic repair, the Architect -> Reviewer loop and approval safety.

The regression case is a real run (fixtures/actor_loss, copied from a DeepSeek project): the Architect's review-fix
revision returned `"actors": []` while every use case and sequence still named the actor 'Librarian', which turned one
lost definition into 11 errors and 6 warnings. No test here calls a real model.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from wingman.agents import Architect
from wingman.api import create_app
from wingman.models.design import Actor, DesignModel, DesignRevision
from wingman.models.requirements import RequirementsDoc
from wingman.models.review import Finding, ReviewReport
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools.design_quality import (
    apply_repairs, assess, auto_repair, fix_instruction, group_findings, propose_repairs, verify_repairs,
)
from wingman.tools.design_rules import check_design
from wingman.tools.docs import design_diff
from wingman.tools.plantuml import PlantUMLRenderer

CASE = Path(__file__).parent / "fixtures" / "actor_loss"


def load(name: str, model):
    return model.model_validate(json.loads((CASE / name).read_text(encoding="utf-8")))


@pytest.fixture
def lm():
    return (load("design_v1.json", DesignModel), load("design_v2.json", DesignModel),
            load("requirements.json", RequirementsDoc), load("review_v2.json", ReviewReport))


def with_actors(design: DesignModel, actors: list[Actor]) -> DesignModel:
    return design.model_copy(update={"actors": actors})


# --- the real case ----------------------------------------------------------------------------------------------


def test_real_case_one_lost_actor_is_one_root_cause(lm):
    v1, v2, req, review = lm
    assert [a.name for a in v1.actors] == ["Librarian"] and v2.actors == []
    assert not [f for f in check_design(v1, req)[0] if f.severity == "error"]  # v1 was clean

    groups = group_findings(review.findings, v2)  # the stored report predates rule/subject: legacy parsing
    assert len(review.findings) == 27 and len(groups) == 7
    actor = groups[0]
    assert actor.key == "undefined-actor:Librarian" and actor.severity == "error"
    assert len(actor.finding_ids) == 17  # 11 use-case errors + 6 sequence-participant warnings
    assert {e for e in actor.elements if e.startswith("UC-")} == {f"UC-{i}" for i in range(1, 12)}
    assert "11 use cases and 6 sequence diagrams" in actor.explanation
    assert sum(g.severity == "error" for g in groups) == 1
    notes = next(g for g in groups if g.rule == "missing-sequence")
    assert len(notes.finding_ids) == 5 and notes.severity == "info"


def test_fresh_findings_group_the_same_way_as_legacy_ones(lm):
    _, v2, req, review = lm
    fresh, _ = check_design(v2, req)
    assert all(f.rule for f in fresh)
    legacy = [f.model_copy(update={"rule": "", "subject": ""}) for f in fresh]
    assert [g.key for g in group_findings(fresh, v2)] == [g.key for g in group_findings(legacy, v2)]


def test_previous_version_proves_a_safe_restore(lm):
    v1, v2, req, review = lm
    quality = assess(v2, req, review.findings, previous=v1, change_note="Fixed three review findings.")
    [repair] = quality.repairs
    assert repair.id == "restore-actor:Librarian" and repair.kind == "restore" and repair.safe
    assert quality.groups[0].repair_ids == [repair.id]
    assert quality.needs_judgement == []

    repaired = apply_repairs(v2, [repair])
    check = verify_repairs(v2, repaired, req, [repair], check_design(v2, req)[0])
    assert check.ok and check.resolved == ["undefined-actor:Librarian"]
    assert not [f for f in check.findings if f.severity == "error"]
    # Only the actor came back; every other element is exactly as the revision left it.
    assert design_diff(v2, repaired) == {"added": ["actor:Librarian"], "removed": [], "changed": []}
    assert repaired.actors[0] == v1.actors[0]


def test_without_history_the_requirements_role_is_only_a_proposal(lm):
    _, v2, req, review = lm
    [repair] = assess(v2, req, review.findings).repairs
    assert repair.kind == "add-actor" and not repair.safe  # human/system is assumed: the developer decides
    assert auto_repair(v2, req)[1] == []                  # and nothing is applied automatically


def test_a_mentioned_removal_is_not_restored_automatically(lm):
    v1, v2, req, review = lm
    [repair] = assess(v2, req, review.findings, previous=v1, change_note="Removed the Librarian actor.").repairs
    assert repair.kind == "restore" and not repair.safe
    assert auto_repair(v2, req, previous=v1, change_note="Removed the Librarian actor.")[1] == []


def test_auto_repair_of_the_real_revision(lm):
    v1, v2, req, _ = lm
    repaired, applied = auto_repair(v2, req, previous=v1, change_note="Fixed three review findings.")
    assert [r.id for r in applied] == ["restore-actor:Librarian"]
    assert len(repaired.classes) == 17 and len(repaired.sequences) == 6  # the revision's real fixes are kept


# --- other names, schemas and problems ------------------------------------------------------------------------------


def test_no_evidence_means_no_repair(design, requirements):
    broken = design.model_copy(deep=True)
    broken.use_cases[0].actors = ["Auditor"]
    findings, _ = check_design(broken, requirements)
    quality = assess(broken, requirements, findings)
    group = next(g for g in quality.groups if g.key == "undefined-actor:Auditor")
    assert group.repair_ids == [] and group.key in quality.needs_judgement
    assert auto_repair(broken, requirements) == (broken, [])


def test_spelling_variants_are_normalized_safely(design, requirements):
    name = design.actors[0].name
    variant = name.lower() if name.lower() != name else name.upper()
    broken = design.model_copy(deep=True)
    for uc in broken.use_cases:
        uc.actors = [variant if a == name else a for a in uc.actors]
    for seq in broken.sequences:
        seq.participants = [variant if p == name else p for p in seq.participants]
        for step in seq.steps:
            step.source = variant if step.source == name else step.source
            step.target = variant if step.target == name else step.target
    repaired, applied = auto_repair(broken, requirements)
    assert [r.kind for r in applied] == ["normalize"]
    assert repaired == design  # exactly the original again


def test_two_missing_actors_are_two_root_causes(lm):
    _, v2, req, _ = lm
    broken = v2.model_copy(deep=True)
    broken.use_cases[0].actors = ["Librarian", "Clock"]
    groups = group_findings(check_design(broken, req)[0], broken)
    keys = [g.key for g in groups if g.severity == "error"]
    assert keys == ["undefined-actor:Librarian", "undefined-actor:Clock"]
    repairs = propose_repairs(broken, req, check_design(broken, req)[0])
    assert [r.id for r in repairs] == ["add-actor:Librarian"]  # Clock is no requirements role: no repair


def test_ambiguous_spelling_is_not_guessed(design, requirements):
    broken = design.model_copy(deep=True)
    real = broken.actors[0]
    broken.actors.append(real.model_copy(update={"name": real.name.upper()}))
    broken.actors[0] = real.model_copy(update={"name": real.name.lower()})
    findings, _ = check_design(broken, requirements)
    quality = assess(broken, requirements, findings)
    assert not [r for r in quality.repairs if r.kind == "normalize" and r.name_from == real.name]


def test_class_typo_in_relationship_and_method_typo_in_sequence(design, requirements):
    broken = design.model_copy(deep=True)
    rel = broken.relationships[0]
    original_target = rel.target
    rel.target = original_target.lower()
    step = next(s for seq in broken.sequences for s in seq.steps
                if s.kind == "call" and any(c.name == s.target and c.methods for c in broken.classes))
    original_text = step.text
    method = original_text.split("(")[0]
    step.text = method.replace("_", "").upper() + "(" + original_text.split("(", 1)[1]
    repaired, applied = auto_repair(broken, requirements)
    assert {r.kind for r in applied} == {"normalize"} and len(applied) == 2
    assert repaired.relationships[0].target == original_target
    assert not [f for f in check_design(repaired, requirements)[0] if f.severity == "error"]


def test_removed_class_is_proposed_not_restored(design, requirements):
    revised = design.model_copy(deep=True)
    victim = next(c.name for c in revised.classes if any(victim_ref(r, c.name) for r in revised.relationships))
    revised.classes = [c for c in revised.classes if c.name != victim]
    findings, _ = check_design(revised, requirements)
    repairs = propose_repairs(revised, requirements, findings, previous=design)
    restore = next(r for r in repairs if r.id == f"restore-class:{victim}")
    assert not restore.safe
    assert auto_repair(revised, requirements, previous=design)[1] == []


def victim_ref(rel, name):
    return name in (rel.source, rel.target)


def test_identical_duplicates_are_deduplicated_different_ones_are_not(design, requirements):
    dup = design.model_copy(deep=True)
    dup.decisions.append(dup.decisions[0])
    dup.use_cases.append(dup.use_cases[0])
    repaired, applied = auto_repair(dup, requirements)
    assert [r.kind for r in applied] == ["dedupe"] and repaired.use_cases == design.use_cases

    diff = design.model_copy(deep=True)
    diff.use_cases.append(diff.use_cases[0].model_copy(update={"name": "Something else"}))
    findings, _ = check_design(diff, requirements)
    assert not [r for r in propose_repairs(diff, requirements, findings) if r.kind == "dedupe"]


def test_verification_rejects_repairs_that_touch_more_than_announced(lm):
    v1, v2, req, review = lm
    [repair] = assess(v2, req, review.findings, previous=v1).repairs
    tampered = apply_repairs(v2, [repair])
    tampered.decisions[0].title = "Something nobody asked for"
    check = verify_repairs(v2, tampered, req, [repair], check_design(v2, req)[0])
    assert not check.ok and check.unexpected_changes == [v2.decisions[0].id]


def test_fix_instruction_is_one_line_per_root_cause(lm):
    _, v2, _, review = lm
    groups = [g for g in group_findings(review.findings, v2) if g.severity == "error"]
    text = fix_instruction(groups)
    assert text.count("\n- ") == 1 and "Undefined actor: Librarian" in text
    assert "return all actors" in text


def test_llm_findings_stay_separate_groups():
    findings = [Finding(id="L-1", severity="warning", category="quality", message="A", source="llm"),
                Finding(id="L-2", severity="warning", category="quality", message="B", source="llm")]
    assert [g.key for g in group_findings(findings)] == ["ai-review:L-1", "ai-review:L-2"]


# --- the orchestrated loop --------------------------------------------------------------------------------------


@pytest.fixture
def orch(settings, router):
    renderer = PlantUMLRenderer(settings.plantuml_url, public_fallback=False)
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router, renderer)


def seeded(orch, req: RequirementsDoc):
    project = orch.store.create("Library", "A library CLI.")
    project.write("requirements", req, agent="analyst", summary="seed")
    meta = project.meta()
    meta.approved_versions["requirements"] = 1
    project.save_meta(meta)
    return project


def patch_architect(monkeypatch, initial: DesignModel, revisions: list[DesignModel]):
    calls = []

    async def design(self, requirements):
        return initial

    async def revise(self, design_, requirements, instruction, toolbox=None):
        calls.append(instruction)
        return DesignRevision(design=revisions[min(len(calls), len(revisions)) - 1], change_summary="Fixed it.")

    monkeypatch.setattr(Architect, "design", design)
    monkeypatch.setattr(Architect, "revise", revise)
    return calls


def with_unknown_requirement(design: DesignModel) -> DesignModel:
    broken = design.model_copy(deep=True)
    broken.use_cases[0].requirement_ids.append("REQ-99")
    return broken


async def test_loop_repairs_the_lost_actor_without_a_second_llm_call(orch, monkeypatch, lm):
    v1, v2, req, _ = lm
    calls = patch_architect(monkeypatch, with_unknown_requirement(v1), [v2])
    project = seeded(orch, req)
    await orch._generate_design(project)

    assert len(calls) == 1 and calls[0].count("\n- ") == 1  # one targeted instruction, one root cause
    design = project.read("design", DesignModel)
    assert [a.name for a in design.actors] == ["Librarian"] and len(design.classes) == 17
    review = project.read("review", ReviewReport)
    assert not review.errors
    history = [h for h in project.history() if h["artefact"] == "design"]
    assert len(history) == 2 and "repaired 1 reference problem" in history[-1]["summary"]
    chat = project.chat()
    assert any(m["kind"] == "notice" and "Restore the actor 'Librarian'" in m["text"] for m in chat)
    final = [m for m in chat if m["kind"] == "review"][-1]
    assert "findings" not in final["payload"] and "Review" in final["text"]
    assert project.meta().phases["design"].status == "review"


async def test_unchanged_problems_are_not_sent_to_the_architect_twice(orch, monkeypatch, lm):
    v1, _, req, _ = lm
    stuck = with_unknown_requirement(v1)
    calls = patch_architect(monkeypatch, stuck, [stuck])
    project = seeded(orch, req)
    await orch._generate_design(project)
    assert len(calls) == 1
    assert any("does not ask again" in m["text"] for m in project.chat())
    assert project.read("review", ReviewReport).errors  # remaining problems are shown, not hidden


async def test_new_problems_get_one_more_round_and_then_stop(orch, monkeypatch, lm):
    v1, _, req, _ = lm
    first = with_unknown_requirement(v1)
    second = v1.model_copy(deep=True)
    second.use_cases[1].includes.append("UC-404")
    calls = patch_architect(monkeypatch, first, [second, second])
    project = seeded(orch, req)
    await orch._generate_design(project)
    assert len(calls) == 2  # bounded: AUTO_FIX_ROUNDS
    assert any("introduced 1 new blocking problem" in m["text"] for m in project.chat())


# --- API: quality, repair, approval -----------------------------------------------------------------------------


@pytest.fixture
async def client(settings, router):
    app = create_app(settings, router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        c.app = app
        yield c


async def broken_project(client, lm, *, with_history: bool):
    v1, v2, req, review = lm
    orch = client.app.state.orchestrator
    project = seeded(orch, req)
    if with_history:
        project.write("design", v1, agent="architect", summary="Initial design")
    project.write("design", v2, agent="architect", summary="Review fixes: Fixed three review findings.")
    project.write("review", review, agent="reviewer", summary=review.summary)
    meta = project.meta()
    meta.phases["design"].status = "review"
    project.save_meta(meta)
    return project


async def test_api_reports_groups_and_applies_a_repair(client, lm):
    project = await broken_project(client, lm, with_history=True)
    body = (await client.get(f"/api/projects/{project.id}/design")).json()
    quality = body["quality"]
    assert quality["blocking"] == 11 and quality["blocking_groups"] == 1
    assert quality["groups"][0]["title"] == "Undefined actor: Librarian"
    assert [r["id"] for r in quality["repairs"]] == ["restore-actor:Librarian"]

    # Normal approval is refused while blocking problems exist.
    await client.post(f"/api/projects/{project.id}/approve", json={"phase": "design"})
    await client.app.state.orchestrator.join(project.id)
    assert project.meta().phases["design"].status == "review"

    assert (await client.post(f"/api/projects/{project.id}/design/repairs",
                              json={"repair_ids": ["restore-actor:nobody"]})).status_code == 404
    response = await client.post(f"/api/projects/{project.id}/design/repairs",
                                 json={"repair_ids": ["restore-actor:Librarian"]})
    assert response.status_code == 202
    await client.app.state.orchestrator.join(project.id)

    design = project.read("design", DesignModel)
    assert [a.name for a in design.actors] == ["Librarian"]
    assert project.meta().versions["design"] == 3  # a new, traceable version; v2 stays in the history
    assert project.version("design", 2, DesignModel).actors == []
    review = project.read("review", ReviewReport)
    assert not review.errors and any(f.source == "llm" for f in review.findings)  # AI findings kept
    after = (await client.get(f"/api/projects/{project.id}/design")).json()["quality"]
    assert after["blocking"] == 0 and after["repairs"] == []
    assert any("Applied 1 repair without an AI call" in m["text"] for m in project.chat())


async def test_api_override_still_needs_a_reason_and_is_recorded(client, lm):
    project = await broken_project(client, lm, with_history=False)
    orch = client.app.state.orchestrator
    await client.post(f"/api/projects/{project.id}/approve", json={"phase": "design", "override_reason": "Demo only"})
    await orch.join(project.id)
    assert project.meta().phases["design"].status == "approved"
    changes = (project.internal / "changes.jsonl").read_text(encoding="utf-8")
    assert "override" in changes and "Demo only" in changes and "11 blocking" in changes


async def test_fix_endpoint_rejects_unknown_problems(client, lm):
    project = await broken_project(client, lm, with_history=True)
    response = await client.post(f"/api/projects/{project.id}/design/fix", json={"group_keys": ["nope"]})
    assert response.status_code == 404


async def test_targeted_fix_sends_only_the_chosen_cause_and_rechecks(client, lm, monkeypatch):
    v1, v2, _, review = lm
    calls = patch_architect(monkeypatch, v1, [v1])
    project = await broken_project(client, lm, with_history=False)
    response = await client.post(f"/api/projects/{project.id}/design/fix",
                                 json={"group_keys": ["undefined-actor:Librarian", "ai-review:L-4"]})
    assert response.status_code == 202
    await client.app.state.orchestrator.join(project.id)

    assert len(calls) == 1
    assert "Undefined actor: Librarian" in calls[0] and "REQ-18 AC2" in calls[0]
    assert "SEQ-2 fetches" not in calls[0]  # unchosen problems are not sent
    review_after = project.read("review", ReviewReport)
    assert not review_after.errors
    l4 = next(f for f in review_after.findings if f.id == "L-4")
    assert l4.status == "revised" and "Not re-checked" in l4.status_note        # addressed, but honestly not verified
    l5 = next(f for f in review_after.findings if f.id == "L-5")
    assert l5.message == next(f.message for f in review.findings if f.id == "L-5")  # untouched findings unchanged
    assert l5.status == "open" and "earlier design version" in l5.status_note  # never sent: not called "revised"
    notice = [m for m in project.chat() if m["kind"] == "notice"][-1]
    assert "1 of 1 rule problem resolved" in notice["text"] and "not re-checked automatically" in notice["text"]
    assert project.meta().versions["design"] == 2 and project.meta().phases["design"].status == "review"


async def test_a_failed_ai_fix_changes_nothing(client, lm, monkeypatch):
    from wingman.llm import BudgetExceededError

    async def revise(self, *args):
        raise BudgetExceededError("max_usd_per_project", 1.0, 1.0)

    monkeypatch.setattr(Architect, "revise", revise)
    project = await broken_project(client, lm, with_history=True)
    before = project.read("design", DesignModel)
    await client.post(f"/api/projects/{project.id}/design/fix", json={"group_keys": ["undefined-actor:Librarian"]})
    await client.app.state.orchestrator.join(project.id)
    assert project.read("design", DesignModel) == before and project.meta().versions["design"] == 2
    assert any("budget" in m["text"].lower() for m in project.chat()[-3:])
    # The deterministic repair is still available without any AI budget.
    quality = (await client.get(f"/api/projects/{project.id}/design")).json()["quality"]
    assert [r["id"] for r in quality["repairs"]] == ["restore-actor:Librarian"]


# --- the Architect returns the design unchanged: nothing is resolved, the same call is not offered again ---------

async def test_an_unchanged_architect_fix_resolves_nothing_and_is_not_repeated(settings, router, monkeypatch):
    from wingman.orchestrator import Orchestrator, SuggestionError
    from wingman.store import EventBus, ProjectStore
    from wingman.tools.plantuml import PlantUMLRenderer
    from test_workflow import project_with_design, run

    orch = Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router,
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))
    project = await project_with_design(orch)
    review = project.read("review", ReviewReport)
    review.findings.append(Finding(id="L1", severity="error", category="consistency", source="llm",
                                   message="REQ-1 requires X, but TaskService never checks it. Add the check."))
    project.write("review", review, agent="reviewer", summary="test")
    version = project.meta().versions["design"]
    group = next(g for g in orch.design_quality(project).groups if g.key == "ai-review:L1")
    assert group.title == "REQ-1 requires X, but TaskService never checks it"   # full sentence, not cut mid-word
    assert "Add the check" in group.explanation

    # The Architect answers with the design it was given: nothing changes.
    async def same(self, design, requirements, instruction, toolbox=None):
        return DesignRevision(design=design, change_summary="No change needed.")
    monkeypatch.setattr(Architect, "revise", same)
    await run(orch, project, lambda: orch.fix_design_issues(project.id, ["ai-review:L1"]))
    assert project.meta().versions["design"] == version                          # no new version saved
    after = project.read("review", ReviewReport)
    assert after.unchanged_fixes == {"ai-review:L1": version}
    assert next(f for f in after.findings if f.id == "L1").severity == "error"   # not downgraded to "reported before"
    assert next(g for g in orch.design_quality(project).groups if g.key == "ai-review:L1").fix_unchanged
    assert "unchanged" in project.chat()[-1]["text"]
    with pytest.raises(SuggestionError):
        orch.fix_design_issues(project.id, ["ai-review:L1"])


# --- finding states: open / revised (not re-checked) / accepted --------------------------------------------------

async def test_an_ai_finding_can_be_accepted_with_a_reason_and_reopened(client, lm):
    _, _, _, review = lm
    project = await broken_project(client, lm, with_history=False)
    orch = client.app.state.orchestrator
    stored = project.read("review", ReviewReport)
    error = next(f for f in stored.findings if f.source == "llm")
    stored.findings = [f.model_copy(update={"severity": "error"}) if f.id == error.id else f for f in stored.findings]
    project.write("review", stored, agent="reviewer", summary="one AI finding blocks")
    blocking_before = orch.design_quality(project).blocking
    r = await client.post(f"/api/projects/{project.id}/design/findings/{error.id}", json={"status": "accepted", "reason": "ok"})
    assert r.status_code == 422                                                   # a reason is required
    r = await client.post(f"/api/projects/{project.id}/design/findings/{error.id}",
                          json={"status": "accepted", "reason": "Handled by the CLI layer, not the model"})
    assert r.status_code == 200
    quality = orch.design_quality(project)
    group = next(g for g in quality.groups if g.key == f"ai-review:{error.id}")
    assert group.status == "accepted" and "Handled by the CLI layer" in group.status_note
    assert quality.blocking == blocking_before - 1                                # an accepted finding no longer blocks
    assert any(c["kind"] == "finding_accepted" for c in project._read_jsonl("changes.jsonl"))
    await client.post(f"/api/projects/{project.id}/design/findings/{error.id}", json={"status": "open"})
    assert next(g for g in orch.design_quality(project).groups if g.key == f"ai-review:{error.id}").status == "open"
    assert (await client.post(f"/api/projects/{project.id}/design/findings/R-1", json={"status": "open"})).status_code == 404


def test_old_reports_with_the_text_note_are_read_as_open_not_revised():
    from wingman.orchestrator import LEGACY_NOTE, _normalise_legacy
    old = Finding(id="L-9", severity="warning", category="quality", source="llm", message="Booking lacks court" + LEGACY_NOTE)
    new = _normalise_legacy(old)
    assert new.message == "Booking lacks court" and new.status == "open" and "not re-checked" in new.status_note
