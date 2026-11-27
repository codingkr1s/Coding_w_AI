"""Phase gates, agent hand-offs and the developer-in-the-loop workflow.

Agents never call each other. They read and write artefacts in the project
store (a blackboard); the orchestrator decides who acts next, based on the phase
state machine and on the Coordinator's routing of developer messages. Nothing
moves past a phase gate until the developer approves it.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from typing import Any, Awaitable, Callable

from .agents import AgentContext, Architect, Coordinator, DesignReviewer, RequirementsAnalyst
from .agents.devops import DevOps
from .config import Settings
from .llm import (
    BudgetExceededError, BudgetLimits, CallScope, LLMCache, LLMRouter, LLMUnavailableError, OperationState,
    ProjectTotals, ProviderQuotaError,
)
from .models.design import DesignModel
from .models.project import PhaseState, ProjectMeta
from .models.requirements import Answer, AnsweredRound, Clarifications, RequirementsDoc
from .models.requirements_ai import AiReview, ReviewIssue, Suggestion, Suggestions
from .models.review import ReviewReport
from .store import EventBus, Project, ProjectStore
from .assistant import TOPIC_AGENT, VIEW_TOPIC, AssistantMixin, is_approval_request, is_secret_request, is_shell_request, redact
from .changes import ChangeMixin, intent_note
from .outcomes import operation_result
from .failures import classify_failure, interrupted as interrupted_failure
from .tools.change_intent import classify as classify_change
from .lifecycle import LifecycleMixin
from .repair_session import RepairSessionMixin
from .insights import InsightsMixin
from .verify import VerificationMixin
from .tools.docs import (
    describe_requirements_diff,
    design_diff,
    unrequested_changes,
    unrequested_removals,
    highest_number,
    requirements_diff,
    requirements_markdown,
)
from .tools.design_quality import (
    DesignQuality, apply_repairs, assess, auto_repair, fix_instruction, group_findings, verify_repairs,
)
from .tools.design_rules import check_design
from .tools.plantuml import PlantUMLRenderer
from .tools.uml import render_views

log = logging.getLogger("wingman")

MAX_CLARIFICATION_ROUNDS = 2
AUTO_FIX_ROUNDS = 2  # LLM revisions at most; a round with the same blocking causes as the last is skipped
_PERSISTED_EVENTS = {"activity", "llm", "phase", "artefact", "operation", "tool"}

Job = Callable[[Project], Awaitable[None]]


ASSIST_ACTIONS = {
    "explain": "Explain this requirement",
    "check": "Check for missing details",
    "suggest": "Suggest a clearer version",
    "impact": "What would change if I modify this?",
}


class SuggestionError(Exception):
    """A suggestion or review issue can no longer be applied (resolved already, outdated, or without a change)."""


class BusyError(Exception):
    """The agents are still working on this project."""


class Orchestrator(AssistantMixin, ChangeMixin, InsightsMixin, VerificationMixin, RepairSessionMixin, LifecycleMixin):
    def __init__(self, settings: Settings, store: ProjectStore, bus: EventBus,
                 router: LLMRouter, renderer: PlantUMLRenderer):
        self.settings = settings
        self.store = store
        self.bus = bus
        self.router = router
        self.renderer = renderer
        self._running: set[str] = set()
        self._tasks: dict[str, asyncio.Task] = {}
        self._ops: dict[str, OperationState] = {}   # the operation (background job) each busy project runs
        self._accounted: dict[str, tuple[int, int]] = {}  # op id -> (calls, cached) already added to a ChangePlan
        # Run & Preview state for the assistant (set by api_runtime.register): a deterministic text, no Docker call
        self.runtime_context: Callable[[Project], str] | None = None

    # --- entry points (called by the API; long work runs in the background) ---

    def is_busy(self, project_id: str) -> bool:
        return project_id in self._running

    def start_project(self, project_id: str) -> None:
        self._launch(project_id, "clarifying the idea", self._clarify)

    def submit_answers(self, project_id: str, answers: list[dict[str, Any]]) -> None:
        self._launch(project_id, "processing your answers", lambda p: self._answers(p, answers))

    def developer_message(self, project_id: str, text: str, context: dict[str, Any] | None = None) -> None:
        self._launch(project_id, "handling your message", lambda p: self._message(p, text, context))

    # --- P1 assistance: every AI action is explicit; changes come back as proposals --------------------

    def assist(self, project_id: str, action: str, requirement_id: str, text: str | None = None) -> None:
        project = self.store.get(project_id)
        doc = project.read("requirements", RequirementsDoc)
        if action not in ASSIST_ACTIONS:
            raise SuggestionError(f"Unknown action '{action}'.")
        if not doc or requirement_id not in {r.id for r in doc.requirements}:
            raise SuggestionError(f"{requirement_id} does not exist.")
        self._launch(project_id, ASSIST_ACTIONS[action].lower(), lambda p: self._assist(p, action, requirement_id, text))

    def review_requirements(self, project_id: str) -> None:
        if not self.store.get(project_id).exists("requirements"):
            raise SuggestionError("There are no requirements to review yet.")
        self._launch(project_id, "reviewing the requirements", self._review_requirements)

    def resolve_suggestion(self, project_id: str, suggestion_id: str, accept: bool) -> int | None:
        """Accept (apply through the normal edit path, so versioning and stale marking apply) or reject. No LLM."""
        if self.is_busy(project_id):
            raise BusyError("The agents are still working; try again in a moment.")
        project = self.store.get(project_id)
        stored = project.read("suggestions", Suggestions) or Suggestions()
        item = next((i for i in stored.items if i.id == suggestion_id), None)
        if item is None:
            raise KeyError(suggestion_id)
        if item.status != "pending":
            raise SuggestionError("This suggestion was already resolved.")
        if accept and item.base_version != project.meta().versions.get("requirements", 0):
            raise SuggestionError("The requirements changed after this suggestion was made. Ask again for a current one.")
        version = self.edit_requirements(project_id, item.document, origin="Accepted AI suggestion") if accept else None
        item.status = "accepted" if accept else "rejected"
        project.put("suggestions", stored)
        self._publish(project, {"type": "artefact", "artefact": "suggestions", "version": 0, "agent": "developer"})
        return version

    def resolve_issue(self, project_id: str, issue_id: str, accept: bool) -> int | None:
        if self.is_busy(project_id):
            raise BusyError("The agents are still working; try again in a moment.")
        project = self.store.get(project_id)
        review = project.read("airreview", AiReview)
        issue = next((i for i in review.issues if i.id == issue_id), None) if review else None
        if review is None or issue is None:
            raise KeyError(issue_id)
        if issue.status != "open":
            raise SuggestionError("This finding was already resolved.")
        if accept and review.requirements_version != project.meta().versions.get("requirements", 0):
            raise SuggestionError("The requirements changed after this review. Run the review again for a current fix.")
        version = None
        if accept:
            if not issue.fix:
                raise SuggestionError("This finding has no proposed change. Edit the requirement or ask the AI instead.")
            doc = project.read("requirements", RequirementsDoc)
            fix = issue.fix[0].model_copy(deep=True)
            ids = [r.id for r in doc.requirements]
            if fix.id in ids:
                requirements = [fix if r.id == fix.id else r for r in doc.requirements]
            elif fix.id == "REQ-NEW":
                fix.id = f"REQ-{self.next_requirement_number(project)}"
                requirements = [*doc.requirements, fix]
            else:
                raise SuggestionError(f"{fix.id} no longer exists, so this change cannot be applied.")
            if "AI review" not in fix.source:
                fix.source = [*fix.source, "AI review"]
            version = self.edit_requirements(project_id, doc.model_copy(update={"requirements": requirements}),
                                             origin="Accepted AI review fix")
        issue.status = "accepted" if accept else "dismissed"
        project.put("airreview", review)
        self._publish(project, {"type": "artefact", "artefact": "airreview", "version": 0, "agent": "developer"})
        return version

    def approve(self, project_id: str, phase: str, override: str | None = None) -> None:
        self._launch(project_id, f"approving {phase}", lambda p: self._approve(p, phase, override))

    def propagate(self, project_id: str) -> None:
        self._launch(project_id, "propagating changes", self._propagate)

    # P4-P7 (the steps themselves are implemented in lifecycle.py)

    def generate_code(self, project_id: str, overwrite: bool = False, override: str | None = None,
                      replace_repaired: bool = False) -> None:
        self._launch(project_id, "generating code", lambda p: self._generate_code(p, overwrite, override, replace_repaired),
                     phase="code")

    def generate_tests(self, project_id: str, overwrite: bool = False, override: str | None = None) -> None:
        self._launch(project_id, "writing tests", lambda p: self._generate_tests(p, overwrite, override), phase="tests")

    def run_tests(self, project_id: str, force: bool = False) -> None:
        self._launch(project_id, "running tests", lambda p: self._run_tests(p, force), phase="tests")

    def diagnose(self, project_id: str, group_keys: list[str] | None = None) -> None:
        self._launch(project_id, "diagnosing failures", lambda p: self._diagnose(p, group_keys or None), phase="tests")

    def apply_proposal(self, project_id: str, override: str | None = None) -> None:
        self._launch(project_id, "applying the change", lambda p: self._apply_proposal(p, override))

    def generate_deploy(self, project_id: str, override: str | None = None) -> None:
        self._launch(project_id, "preparing deployment", lambda p: self._generate_deploy(p, override), phase="deploy")

    def validate_deploy(self, project_id: str) -> None:
        self._launch(project_id, "validating deployment", self._validate_deploy, phase="deploy")

    def apply_deploy_repair(self, project_id: str, repair_id: str) -> None:
        self._launch(project_id, "repairing deployment", lambda p: self._apply_deploy_repair(p, repair_id), phase="deploy")

    def scan_drift(self, project_id: str) -> None:
        self._launch(project_id, "scanning for drift", lambda p: self._sync_call(self._scan_drift, p),
                     phase="maintenance")

    def reconcile(self, project_id: str, direction: str, accept: list[str] | None = None) -> None:
        self._launch(project_id, "reconciling code and design", lambda p: self._reconcile(p, direction, accept),
                     phase="maintenance")

    def change_request(self, project_id: str, text: str) -> None:
        self._launch(project_id, "handling the change request", lambda p: self._change_request(p, text),
                     phase="maintenance")

    async def _sync_call(self, fn, project: Project) -> None:
        fn(project)

    def recover_interrupted(self) -> None:
        """After a restart: a write a crash interrupted is completed or discarded (store.repair_versions), and a job
        that was running when the process died is reported and its unfinished follow-up marking is re-derived."""
        for listed in self.store.list():
            project = self.store.get(listed.id)
            try:
                repaired = project.repair_versions()
            except Exception:
                log.exception("version repair failed for %s", listed.id)
                repaired = []
            meta = project.meta()
            if not meta.job:
                if repaired:
                    self._say(project, "system", "Recovered after a restart: " + "; ".join(repaired) + ".", kind="notice")
                continue
            try:
                repaired += self._rederive_after_interruption(project)
            except Exception:
                log.exception("re-deriving the state failed for %s", listed.id)
            phase = meta.job.get("phase", "")
            label = meta.job.get("label", "working")
            if phase and meta.phases[phase].status == "active":
                self._phase(project, phase, "failed", f"Interrupted while {label}; retry")
            meta = project.meta()
            meta.job = None
            meta.last_failure = interrupted_failure(label, phase)
            project.save_meta(meta)
            self._say(project, "system", "The previous agent job was interrupted by a restart. Nothing was lost; "
                      "retry the step." + (" Recovered: " + "; ".join(repaired) + "." if repaired else ""), kind="error")

    def _rederive_after_interruption(self, project: Project) -> list[str]:
        """The follow-up markings an interrupted operation may not have reached, derived again from the stored
        versions (the same rules the normal paths apply): newer requirements make the design stale, a newer design makes
        code built from an older one stale, evidence for other content is stale."""
        from .models.code import CodeManifest, DeployReport, TestReport
        from .tools.docs import design_diff
        meta = project.meta()
        done: list[str] = []
        basis = meta.basis.get("design", 0)
        if project.exists("design") and basis and meta.phases["design"].status in ("review", "approved") \
                and meta.versions.get("requirements", 0) > basis:
            old = project.version("requirements", basis, RequirementsDoc)
            new = project.read("requirements", RequirementsDoc)
            if old is not None and new is not None and any(requirements_diff(old, new).values()):
                self._phase(project, "design", "stale", "Requirements changed since the design was made")
                self._phase(project, "refinement", "stale", "Requirements changed since the design was made")
                done.append("design marked stale (newer requirements)")
        manifest = project.read("code", CodeManifest)
        if manifest is not None and manifest.design_version and meta.phases["code"].status in ("review", "approved") \
                and meta.versions.get("design", 0) > manifest.design_version:
            old_d = project.version("design", manifest.design_version, DesignModel)
            new_d = project.read("design", DesignModel)
            if old_d is not None and new_d is not None and any(design_diff(old_d, new_d).values()):
                self._phase(project, "code", "stale", "The design changed")
                done.append("code marked stale (newer design)")
        report = project.read("testrun", TestReport)
        if report is not None and meta.phases["tests"].status in ("review", "approved") and not self._currency(project, report).valid:
            self._phase(project, "tests", "stale", "The code changed since the last test run")
            done.append("tests marked stale")
        deploy = project.read("deploy", DeployReport)
        if deploy is not None and deploy.validated and meta.phases["deploy"].status in ("review", "approved") \
                and not self.deploy_status(project)["current"]:
            self._phase(project, "deploy", "stale", "Files changed since the deployment was validated")
            done.append("deployment marked stale")
        return done

    def edit_requirements(self, project_id: str, doc: RequirementsDoc, origin: str = "Developer edit") -> int:
        """A direct edit by the developer (or an AI proposal the developer accepted): saved synchronously, no LLM."""
        if self.is_busy(project_id):
            raise BusyError("The agents are still working; try again in a moment.")
        project = self.store.get(project_id)
        ids = [r.id for r in doc.requirements]
        bad = [i for i in ids if not re.fullmatch(r"REQ-\d+", i)]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if bad or dupes or not ids:
            raise SuggestionError("Not saved: " + ("there must be at least one requirement" if not ids else
                                  ("ids must look like REQ-<number>: " + ", ".join(bad[:5]) if bad else
                                   "duplicate ids: " + ", ".join(dupes))) + ".")
        old = project.read("requirements", RequirementsDoc)
        if old == doc:
            return project.meta().versions.get("requirements", 0)
        diff = requirements_diff(old, doc)
        summary = _diff_phrase(diff) or "edited summary, roles or assumptions"
        version = self._save_requirements(project, doc, agent="developer", summary=f"{origin}: {summary}")
        text = (f"Edited the requirements directly ({summary})." if origin == "Developer edit"
                else f"{origin}: applied ({summary}).")
        self._say(project, "developer", text, kind="edit", payload={"artefact": "requirements", "diff": diff})
        self._requirements_changed(project)
        return version

    def pending_questions(self, project: Project) -> bool:
        clar = project.read("clarifications", Clarifications)
        return bool(clar and clar.rounds and not clar.rounds[-1].answers and not project.exists("requirements"))

    async def join(self, project_id: str) -> None:
        """Wait until the current background job of a project finishes (used by tests)."""
        while (task := self._tasks.get(project_id)) is not None and not task.done():
            await task

    def _launch(self, project_id: str, label: str, job: Job, phase: str = "", fresh: bool = False) -> str:
        if self.is_busy(project_id):
            raise BusyError("The agents are still working on the previous step; try again in a moment.")
        self._running.add(project_id)
        op = OperationState(op_id=uuid.uuid4().hex[:8], label=label, fresh=fresh)
        self._ops[project_id] = op
        self._tasks[project_id] = asyncio.create_task(self._run(project_id, label, job, phase))
        return op.op_id

    async def _run(self, project_id: str, label: str, job: Job, phase: str = "") -> None:
        try:
            await self._run_job(project_id, label, job, phase)
        except Exception:   # the job's own errors are handled inside; this is the bookkeeping around it
            log.exception("job bookkeeping failed while %s", label)
        finally:
            # Never leave a project "busy" (every endpoint would answer 409 until a restart).
            if project_id in self._running:
                log.error("job bookkeeping failed while %s; releasing the project", label)
                self._running.discard(project_id)
                self._ops.pop(project_id, None)
                try:
                    self._publish(self.store.get(project_id), {"type": "busy", "busy": False})
                except Exception:
                    log.exception("could not publish the busy=false event")

    async def _run_job(self, project_id: str, label: str, job: Job, phase: str = "") -> None:
        project = self.store.get(project_id)
        meta = project.meta()
        op = self._ops.get(project_id)
        meta.job = {"label": label, "phase": phase, "op": op.op_id if op else ""}  # persisted: a crash leaves a trace
        project.save_meta(meta)
        self._publish(project, {"type": "busy", "busy": True, "label": label})
        self._publish(project, {"type": "operation", "status": "started", "label": label, "phase": phase})
        outcome, detail, failure = "completed", "", None
        consent_at_start = meta.fallback_consent
        started_at = time.time()
        try:
            await job(project)
        except Exception as e:  # every failure is classified and explained; none fails silently
            if not isinstance(e, LLMUnavailableError):
                log.exception("job failed while %s", label)
            failure = classify_failure(e, label, phase)
            outcome = failure["category"] if failure["category"] in ("budget", "quota") else "failed"
            detail = str(e)
            self._fail(project, phase, failure)
        finally:
            meta = project.meta()
            meta.job = None
            if consent_at_start is not None and meta.fallback_consent == consent_at_start:
                meta.fallback_consent = None   # a one-time permission covers exactly one operation
            if failure is not None:
                meta.last_failure = failure
            elif meta.last_failure and meta.last_failure.get("label") == label:
                meta.last_failure = None   # the same step succeeded: the earlier failure is resolved
            project.save_meta(meta)
            calls, cached = (op.calls, op.cached) if op else (0, 0)
            # What the operation found (e.g. "image built; the application failed to start"), apart from whether it ran.
            result = None if failure is not None else operation_result(project, label, started_at)
            self._publish(project, {"type": "operation", "status": outcome, "label": label, "phase": phase,
                                    "calls": calls, "cached": cached, "detail": detail[:300],
                                    **({"category": failure["category"]} if failure else {}),
                                    **({"result": result} if result else {})})
            self._running.discard(project_id)
            self._ops.pop(project_id, None)
            self._publish(project, {"type": "busy", "busy": False})

    def _fail(self, project: Project, phase: str, failure: dict[str, Any]) -> None:
        self._say(project, "system", f"**{failure['title']}** while {failure['label']}. {failure['detail']}\n\n"
                  f"{failure['recovery']}", kind="error", payload={"failure": failure})
        if phase and project.meta().phases[phase].status == "active":
            self._phase(project, phase, "failed", failure["title"][:120])

    # --- P1: requirements ------------------------------------------------------

    async def _clarify(self, project: Project) -> None:
        meta = project.meta()
        clar = project.read("clarifications", Clarifications) or Clarifications()
        round_no = len(clar.rounds) + 1
        if round_no > MAX_CLARIFICATION_ROUNDS:
            await self._draft(project)
            return

        analyst = RequirementsAnalyst(self._context(project))
        result = await analyst.clarify(meta.description, clar, round_no)
        if result.ready_to_draft or not result.questions:
            analyst.say(f"{result.understanding}\n\nThat settles my open questions. I'll draft the requirements now.")
            await self._draft(project)
            return

        clar.rounds.append(AnsweredRound(understanding=result.understanding, questions=result.questions))
        project.write("clarifications", clar, agent="analyst",
                      summary=f"Round {round_no}: {len(result.questions)} questions")
        self._publish(project, {"type": "artefact", "artefact": "clarifications"})
        analyst.say(
            f"{result.understanding}\n\nBefore I write requirements, I need a few decisions from you. "
            "Pick an option or type your own answer; skipped questions use my default.",
            kind="questions",
            payload={"round": round_no, "questions": [q.model_dump() for q in result.questions]},
        )
        self._phase(project, "requirements", "active", "Waiting for your answers")

    async def _answers(self, project: Project, raw: list[dict[str, Any]]) -> None:
        clar = project.read("clarifications", Clarifications)
        if not clar or not clar.rounds or clar.rounds[-1].answers:
            raise ValueError("there are no open questions to answer")
        given = {a.get("question_id"): (a.get("answer") or "").strip() for a in raw}
        current = clar.rounds[-1]
        current.answers = [
            Answer(question_id=q.id, question=q.question, answer=given.get(q.id) or q.default,
                   used_default=not given.get(q.id))
            for q in current.questions
        ]
        project.write("clarifications", clar, agent="developer", summary=f"Answered round {len(clar.rounds)}")
        self._say(project, "developer", "\n\n".join(
            f"**{a.question_id}** {a.question}\n→ {a.answer}" + (" _(default)_" if a.used_default else "")
            for a in current.answers
        ), kind="answers")
        await self._clarify(project)

    async def _draft(self, project: Project) -> None:
        self._phase(project, "requirements", "active", "Drafting requirements")
        meta = project.meta()
        clar = project.read("clarifications", Clarifications) or Clarifications()
        analyst = RequirementsAnalyst(self._context(project))
        doc = _unique_ids(await analyst.draft(meta.description, clar))
        self._save_requirements(project, doc, agent="analyst", summary="Initial draft")
        self._phase(project, "requirements", "review", f"{len(doc.requirements)} requirements drafted")
        functional = sum(r.type == "functional" for r in doc.requirements)
        analyst.say(
            f"I drafted **{len(doc.requirements)} requirements** ({functional} functional, "
            f"{len(doc.requirements) - functional} non-functional), each with acceptance criteria. "
            "Review them in the **Requirements** tab: edit them yourself, or ask me for a change and I will propose it for you to accept. "
            "Approve them when you are happy, and the Architect starts on the design.",
            kind="artefact", payload={"artefact": "requirements"},
        )

    async def _revise_requirements(self, project: Project, instruction: str) -> None:
        """Applies the change directly. Only used by the explicit Maintenance "change request" command (P7), whose
        result is shown with its impact and which reopens the approval. Chat requests go through _propose_revision."""
        doc = project.read("requirements", RequirementsDoc)
        next_id = self.next_requirement_number(project)
        analyst = RequirementsAnalyst(self._context(project))
        revision = await analyst.revise(doc, instruction, next_id)
        new_doc = _unique_ids(revision.document, start=next_id)
        diff = requirements_diff(doc, new_doc)
        self._save_requirements(project, new_doc, agent="analyst", summary=revision.change_summary)
        analyst.say(revision.change_summary, kind="changes", payload={"artefact": "requirements", "diff": diff})
        self._requirements_changed(project)

    async def _propose_revision(self, project: Project, instruction: str) -> None:
        """A change asked for in chat is PROPOSED, never applied silently; the developer accepts or rejects it."""
        doc = project.read("requirements", RequirementsDoc)
        next_id = self.next_requirement_number(project)
        analyst = RequirementsAnalyst(self._context(project))
        revision = await analyst.revise(doc, instruction, next_id)
        new_doc = _unique_ids(revision.document, start=next_id)
        self._store_suggestion(project, source="chat", requirement_id=None, title="Requested change",
                               rationale=revision.change_summary, document=new_doc)

    def _store_suggestion(self, project: Project, *, source: str, requirement_id: str | None, title: str,
                          rationale: str, document: RequirementsDoc) -> Suggestion | None:
        current = project.read("requirements", RequirementsDoc)
        diff = requirements_diff(current, document)
        if not any(diff.values()):
            self._say(project, "analyst", "I looked at it and would not change anything here.")
            return None
        stored = project.read("suggestions", Suggestions) or Suggestions()
        item = Suggestion(id=f"S{len(stored.items) + 1}", ts=time.time(), source=source, requirement_id=requirement_id,  # type: ignore[arg-type]
                          title=title, rationale=rationale, base_version=project.meta().versions.get("requirements", 0),
                          document=document, diff=diff)
        stored.items.append(item)
        project.put("suggestions", stored)
        self._publish(project, {"type": "artefact", "artefact": "suggestions", "version": 0, "agent": "analyst"})
        self._say(project, "analyst", rationale, kind="suggestion",
                  payload={"suggestion_id": item.id, "requirement_id": requirement_id, "diff": diff})
        return item

    async def _assist(self, project: Project, action: str, requirement_id: str, text: str | None) -> None:
        self._say(project, "developer", ASSIST_ACTIONS[action],
                  payload={"context": {"requirement_id": requirement_id, "action": action}})
        doc = project.read("requirements", RequirementsDoc)
        clar = project.read("clarifications", Clarifications) or Clarifications()
        analyst = RequirementsAnalyst(self._context(project))
        if action == "suggest":
            await self._assist_suggest(project, requirement_id, text or "Make it clearer and fully testable.", source="assist")
        else:
            answer = await analyst.explain_requirement(doc, clar, requirement_id, action, text or "")
            analyst.say(answer, payload={"context": {"requirement_id": requirement_id, "action": action}})

    async def _assist_suggest(self, project: Project, requirement_id: str, instruction: str, source: str = "chat") -> None:
        doc = project.read("requirements", RequirementsDoc)
        clar = project.read("clarifications", Clarifications) or Clarifications()
        out = await RequirementsAnalyst(self._context(project)).suggest_requirement(doc, clar, requirement_id, instruction)
        new_req = out.requirement.model_copy(update={"id": requirement_id})
        if "AI suggestion" not in new_req.source:
            new_req.source = [*new_req.source, "AI suggestion"]
        document = doc.model_copy(update={"requirements": [new_req if r.id == requirement_id else r for r in doc.requirements]})
        self._store_suggestion(project, source=source, requirement_id=requirement_id,
                               title=f"Change to {requirement_id}", rationale=out.rationale, document=document)

    async def _review_requirements(self, project: Project) -> None:
        doc = project.read("requirements", RequirementsDoc)
        clar = project.read("clarifications", Clarifications) or Clarifications()
        version = project.meta().versions.get("requirements", 0)
        project.put("airreview", AiReview(status="in_progress", requirements_version=version, ts=time.time()))
        self._publish(project, {"type": "artefact", "artefact": "airreview", "version": 0, "agent": "analyst"})
        try:
            out = await RequirementsAnalyst(self._context(project)).review_document(doc, clar)
        except Exception as e:  # a failed review must be visible as "failed", never as "no issues"
            log.exception("requirements review failed")
            message = str(e)[:300] or e.__class__.__name__
            project.put("airreview", AiReview(status="failed", requirements_version=version, ts=time.time(), error=message))
            self._publish(project, {"type": "artefact", "artefact": "airreview", "version": 0, "agent": "analyst"})
            self._say(project, "system", f"The AI review failed: {message}", kind="error")
            return
        ids = {r.id for r in doc.requirements}
        issues: list[ReviewIssue] = []
        for n, raw in enumerate(out.issues, 1):
            fix = [f for f in raw.fix[:1] if f.id in ids or f.id == "REQ-NEW"]
            data = raw.model_dump() | {"requirement_ids": [i for i in raw.requirement_ids if i in ids],
                                       "fix": [f.model_dump() for f in fix]}
            issues.append(ReviewIssue(id=f"I{n}", **data))
        project.put("airreview", AiReview(status="issues" if issues else "no_issues", requirements_version=version,
                                          ts=time.time(), summary=out.summary, issues=issues))
        self._publish(project, {"type": "artefact", "artefact": "airreview", "version": 0, "agent": "analyst"})
        self._say(project, "analyst", f"Review finished: {len(issues)} finding{'s' if len(issues) != 1 else ''}." if issues
                  else "Review finished: no findings.", kind="review_done")

    async def _answer_requirements(self, project: Project, question: str) -> None:
        analyst = RequirementsAnalyst(self._context(project))
        doc = project.read("requirements", RequirementsDoc)
        clar = project.read("clarifications", Clarifications) or Clarifications()
        analyst.say(await analyst.answer(doc, clar, question))

    def _save_requirements(self, project: Project, doc: RequirementsDoc, *, agent: str, summary: str) -> int:
        version = project.write("requirements", doc, agent=agent, summary=summary)
        project.write_file("docs/requirements.md", requirements_markdown(project.meta().name, doc))
        self._publish(project, {"type": "artefact", "artefact": "requirements", "version": version, "agent": agent})
        meta = project.meta()
        for phase in ("design", "refinement"):
            if meta.phases[phase].status in ("review", "approved"):
                self._phase(project, phase, "stale", "Requirements changed since the design was made")
        return version

    def _requirements_changed(self, project: Project) -> None:
        meta = project.meta()
        if meta.phases["requirements"].status == "approved":
            self._phase(project, "requirements", "review", "Changed after approval")
        if meta.phases["design"].status == "stale":
            self._say(project, "system",
                      "The design was built from an earlier version of the requirements. Approve the "
                      "requirements again and the Architect will carry the changes into the design.",
                      kind="notice")

    def next_requirement_number(self, project: Project) -> int:
        ids: list[str] = []
        for version in range(1, project.meta().versions.get("requirements", 0) + 1):
            doc = project.version("requirements", version, RequirementsDoc)
            if doc:
                ids += [r.id for r in doc.requirements]
        return highest_number(ids, "REQ") + 1

    # --- P2/P3: design and refinement ----------------------------------------

    async def _generate_design(self, project: Project) -> None:
        try:
            await self._generate_design_run(project)
        except Exception:
            self._phase(project, "design", "failed", "Design generation or its review failed; approve the requirements "
                        "again to retry")
            raise

    async def _generate_design_run(self, project: Project) -> None:
        self._phase(project, "design", "active", "The Architect is designing")
        requirements = project.read("requirements", RequirementsDoc)
        architect = Architect(self._context(project))
        design = await architect.design(requirements)
        # Safe, unambiguous reference fixes are applied before anyone sees the design, and recorded (no LLM).
        design, repairs = auto_repair(design, requirements)
        summary = "Initial design" + (f"; Wingman normalized {len(repairs)} reference(s) deterministically"
                                      if repairs else "")
        await self._save_design(project, design, agent="architect", summary=summary)
        architect.say(_design_summary(design) + " The Design Reviewer is checking it now.",
                      kind="artefact", payload={"artefact": "design"})
        if repairs:
            self._say_repairs(project, repairs, "before the review")
        await self._review(project, auto_fix=True)
        self._phase(project, "design", "review", "Ready for your review")

    async def _revise_design(self, project: Project, instruction: str) -> None:
        requirements = project.read("requirements", RequirementsDoc)
        design = project.read("design", DesignModel)
        architect = Architect(self._context(project))
        revision = await architect.revise(design, requirements, instruction)
        await self._save_design(project, revision.design, agent="architect", summary=revision.change_summary)
        architect.say(revision.change_summary, kind="changes",
                      payload={"artefact": "design", "diff": design_diff(design, revision.design)})
        surprises = unrequested_changes(design, revision.design, instruction)
        if surprises["removed"] or surprises["changed"]:
            parts = []
            if surprises["removed"]:
                parts.append("**removed** " + ", ".join(f"`{s}`" for s in surprises["removed"]))
            if surprises["changed"]:
                parts.append("**modified** " + ", ".join(f"`{s}`" for s in surprises["changed"]))
            self._say(project, "system", "The Architect also " + " and ".join(parts) + ", which your request did not "
                      "mention. If that is not what you wanted, ask for them back, or open the previous design version "
                      "in the history.", kind="notice", payload={"removed": surprises["removed"], "changed": surprises["changed"]})
        self._phase(project, "design", "review", "Changed; review again")
        # No auto-fix: if the developer's change breaks coverage, the developer decides what to do.
        # No LLM review when nothing changed (the previous review still applies).
        await self._review(project, auto_fix=False, semantic=any(design_diff(design, revision.design).values()))

    async def _explain_design(self, project: Project, question: str) -> None:
        architect = Architect(self._context(project))
        requirements = project.read("requirements", RequirementsDoc)
        design = project.read("design", DesignModel)
        architect.say(await architect.explain(design, requirements, question))

    async def _review(self, project: Project, *, auto_fix: bool, semantic: bool = True) -> ReviewReport:
        """Reviewer checks the design; blocking problems are repaired deterministically where the evidence allows, and
        only what remains goes back to the Architect (critic loop, at most AUTO_FIX_ROUNDS LLM revisions).

        The semantic (LLM) review runs once; the re-check after a fix is rule-based, so a fix never costs a second
        review. A round whose blocking root causes are the same as before the previous attempt is not repeated.
        """
        ctx = self._context(project)
        reviewer, architect = DesignReviewer(ctx), Architect(ctx)
        requirements = project.read("requirements", RequirementsDoc)
        design = project.read("design", DesignModel)
        previous = project.read("review", ReviewReport)
        report = await reviewer.review(design, requirements, semantic=semantic)
        if semantic:
            report.ai_design_version, report.ai_reviewed_at = project.meta().versions.get("design", 0), time.time()
            earlier_ai = [f for f in (previous.findings if previous else []) if f.source == "llm"]
            if earlier_ai:
                # A new AI review after a revision: keep ids, accepted decisions and history (never re-number findings
                # the developer already decided on); what is not reported again is "uncertain", not "fixed".
                from .tools.review_reconcile import reconcile
                current, closed, counts = reconcile(earlier_ai, [f for f in report.findings if f.source == "llm"],
                                                    {}, design, report.ai_design_version)
                report.findings = [f for f in report.findings if f.source != "llm"] + current
                report.closed, report.reconciled = closed + (previous.closed if previous else [])[:40], counts
        elif previous is not None:
            # No new AI review: the earlier AI findings stay visible, labelled with the version they were made for.
            report.ai_design_version, report.ai_reviewed_at = previous.ai_design_version, previous.ai_reviewed_at
            report.findings += _carried_over([f for f in previous.findings if f.source == "llm"], set(),
                                             project.meta().versions.get("design", 0))
        llm_carry = [f for f in report.findings if f.source == "llm"]
        attempted: set[frozenset[str]] = set()

        for _ in range(AUTO_FIX_ROUNDS if auto_fix else 0):
            if not report.errors:
                break
            groups = [g for g in group_findings(report.findings, design) if g.severity == "error"]
            signature = frozenset(g.key for g in groups)
            if signature in attempted:
                self._say(project, "system", "The same blocking problems remain after the Architect's last attempt, so "
                          "Wingman does not ask again (that would cost another AI call with the same result). They are "
                          "listed in the Review tab with the options that are left.", kind="notice")
                break
            attempted.add(signature)
            reviewer.say(
                f"I found {_count(report.errors, 'blocking issue')} with {_count(groups, 'root cause')} and sent them "
                "back to the Architect:\n" + "\n".join(f"- {g.title} ({len(g.finding_ids)}×)" for g in groups),
                kind="handoff", payload={"to": "architect", "groups": [g.model_dump() for g in groups]},
            )
            instruction = fix_instruction(groups)
            revision = await architect.revise(design, requirements, instruction)
            # The revision may break references (e.g. drop the actor list): repair what the previous version proves,
            # before saving, and say so.
            revised, repairs = auto_repair(revision.design, requirements, previous=design,
                                           change_note=revision.change_summary)
            summary = f"Review fixes: {revision.change_summary}"
            if repairs:
                summary += f" (Wingman then repaired {len(repairs)} reference problem(s) deterministically)"
            await self._save_design(project, revised, agent="architect", summary=summary)
            architect.say(revision.change_summary, kind="changes",
                          payload={"artefact": "design", "diff": design_diff(design, revised)})
            if repairs:
                self._say_repairs(project, repairs, "in the Architect's revision")
            surprises = unrequested_changes(design, revised, instruction)
            if surprises["removed"]:
                self._say(project, "system", "The revision also **removed** " + ", ".join(
                    f"`{s}`" for s in surprises["removed"]) + ", which the review findings did not mention. Check "
                    "the previous design version in the history if that was not intended.", kind="notice",
                    payload={"removed": surprises["removed"]})
            design = revised
            report = await reviewer.review(design, requirements, semantic=False)
            report.findings += _carried_over(llm_carry, {g.key for g in groups}, project.meta().versions.get("design", 0))
            llm_carry = [f for f in report.findings if f.source == "llm"]
            new_keys = {g.key for g in group_findings(report.errors, design)} - signature
            if new_keys:
                self._say(project, "system", "The revision fixed some problems but introduced "
                          f"{_count(new_keys, 'new blocking problem')}. They are in the Review tab.", kind="notice")

        version = project.write("review", report, agent="reviewer", summary=report.summary)
        self._publish(project, {"type": "artefact", "artefact": "review", "version": version})
        counts = {s: sum(f.severity == s for f in report.findings) for s in ("error", "warning", "info")}
        groups = group_findings(report.findings, design)
        reviewer.say(_review_text(report, counts, groups), kind="review",
                     payload={"counts": counts, "groups": [{"key": g.key, "title": g.title, "severity": g.severity,
                                                            "count": len(g.finding_ids)} for g in groups[:3]]})
        self._phase(project, "refinement", "active", f"{counts['error']} errors, {counts['warning']} warnings")
        return report

    def _say_repairs(self, project: Project, repairs: list, where: str) -> None:
        self._say(project, "system", f"Wingman repaired {_count(repairs, 'reference problem')} {where} without an AI "
                  "call, because the model itself proves the fix:\n" + "\n".join(
                      f"- {r.title}. {r.evidence}" for r in repairs), kind="notice",
                  payload={"repairs": [r.model_dump(include={"id", "title", "kind"}) for r in repairs]})

    # --- Design quality: grouped findings, deterministic repairs, targeted fixes -------------------------------------

    def design_quality(self, project: Project) -> DesignQuality | None:
        design = project.read("design", DesignModel)
        requirements = project.read("requirements", RequirementsDoc)
        if design is None or requirements is None:
            return None
        review = project.read("review", ReviewReport)
        version = project.meta().versions.get("design", 0)
        previous = project.version("design", version - 1, DesignModel) if version > 1 else None
        note = next((h.get("summary", "") for h in reversed(project.history()) if h.get("artefact") == "design"), "")
        # The stored review may be older than the design; rule findings are re-checked against the current model.
        findings, _ = check_design(design, requirements)
        llm = [_normalise_legacy(f) for f in (review.findings if review else []) if f.source == "llm"]
        quality = assess(design, requirements, findings + llm, previous, note)
        unchanged = {k for k, v in (review.unchanged_fixes if review else {}).items() if v == version}
        for group in quality.groups:
            group.fix_unchanged = group.key in unchanged
        return quality

    def set_finding_status(self, project_id: str, finding_id: str, status: str, reason: str = "") -> None:
        """Accept an AI-review finding with a reason (it then stops blocking), or reopen it. No AI call; recorded."""
        if self.is_busy(project_id):
            raise BusyError("The agents are still working; try again in a moment.")
        project = self.store.get(project_id)
        review = project.read("review", ReviewReport)
        finding = next((f for f in (review.findings if review else []) if f.id == finding_id and f.source == "llm"), None)
        if finding is None:
            raise KeyError(finding_id)
        if status == "accepted":
            if len(reason.strip()) < 5:
                raise ValueError("Say why the finding is accepted (at least a few words); the reason is recorded.")
            update = {"status": "accepted", "status_note": f"Accepted: {reason.strip()[:300]}"}
        else:
            update = {"status": "open", "status_note": "Reopened by the developer."}
        review.findings = [_normalise_legacy(f).model_copy(update=update) if f.id == finding_id else f for f in review.findings]
        project.write("review", review, agent="developer", summary=f"{finding_id} {update['status']}")
        self._record_change(project, "finding_" + update["status"], f"AI-review finding {finding_id} {update['status']}: "
                            + (reason.strip()[:200] if status == "accepted" else finding.message[:150]))
        self._publish(project, {"type": "artefact", "artefact": "review"})

    def repair_design(self, project_id: str, repair_ids: list[str]) -> None:
        project = self.store.get(project_id)
        quality = self.design_quality(project)
        known = {r.id: r for r in (quality.repairs if quality else [])}
        missing = [rid for rid in repair_ids if rid not in known]
        if not repair_ids or missing:
            raise KeyError(", ".join(missing) or "no repair selected")
        chosen = [known[r] for r in repair_ids]
        self._launch(project_id, "repairing the design", lambda p: self._repair_design(p, chosen))

    async def _repair_design(self, project: Project, repairs: list) -> None:
        requirements = project.read("requirements", RequirementsDoc)
        design = project.read("design", DesignModel)
        old_review = project.read("review", ReviewReport)
        findings, _ = check_design(design, requirements)
        repaired = apply_repairs(design, repairs)
        check = verify_repairs(design, repaired, requirements, repairs, findings)
        if check.new_blocking or check.unexpected_changes:
            reason = (f"introduced new blocking problems ({', '.join(check.new_blocking)})" if check.new_blocking
                      else f"changed elements it did not announce ({', '.join(check.unexpected_changes)})")
            self._say(project, "system", f"Wingman did not apply the repair: it would have {reason}. "
                      "The design is unchanged.", kind="error")
            return
        was_approved = project.meta().phases["design"].status == "approved"
        await self._save_design(project, repaired, agent="system",
                                summary="Deterministic repair: " + "; ".join(r.title for r in repairs))
        llm = [f for f in (old_review.findings if old_review else []) if f.source == "llm"]
        _, coverage = check_design(repaired, requirements)
        report = ReviewReport(findings=check.findings + llm, summary=_rule_summary(check.findings), coverage=coverage,
                              ai_design_version=old_review.ai_design_version if old_review else 0,
                              ai_reviewed_at=old_review.ai_reviewed_at if old_review else 0.0,
                              closed=old_review.closed if old_review else [])
        version = project.write("review", report, agent="reviewer", summary=report.summary)
        self._publish(project, {"type": "artefact", "artefact": "review", "version": version})
        remaining = sum(f.severity == "error" for f in report.findings)
        self._say(project, "system", f"Applied {_count(repairs, 'repair')} without an AI call: "
                  + "; ".join(r.title for r in repairs) + ". Re-checked: "
                  + (f"{_count(check.resolved, 'problem group')} resolved, " if check.resolved else "")
                  + (f"{_count(remaining, 'blocking issue')} remain." if remaining else "no blocking issues remain."),
                  kind="notice", payload={"repairs": [r.id for r in repairs], "resolved": check.resolved})
        self._phase(project, "design", "review", "Repaired; review again" if was_approved else "Ready for your review")
        self._phase(project, "refinement", "active", f"{remaining} errors")

    # --- AI design re-review (read-only for the design) -------------------------------------------------------

    def rereview_design(self, project_id: str) -> None:
        """Re-run the AI design review on the current design version: one reviewer call, reconciled with the earlier
        AI findings. It never changes the design, its approval, the code or the Change Studio."""
        project = self.store.get(project_id)
        if not project.exists("design") or not project.exists("requirements"):
            raise ValueError("There is no design to review yet.")
        self._launch(project_id, "re-running the AI design review", self._rereview_design)

    async def _rereview_design(self, project: Project) -> None:
        from .tools.review_reconcile import reconcile
        requirements = project.read("requirements", RequirementsDoc)
        design = project.read("design", DesignModel)
        version = project.meta().versions.get("design", 0)
        previous = project.read("review", ReviewReport)
        earlier_ai = [f for f in (previous.findings if previous else []) if f.source == "llm"]
        reviewer = DesignReviewer(self._context(project))
        report = await reviewer.review(design, requirements, semantic=True, previous=earlier_ai)
        new_ai = [f for f in report.findings if f.source == "llm"]
        rules = [f for f in report.findings if f.source != "llm"]
        current, closed, counts = reconcile(earlier_ai, new_ai, reviewer.previous_verdicts, design, version)
        now = project.meta().versions.get("design", 0)
        if now != version:
            # The design moved on while the review ran: keep the result as a review of v{version}, and the rule
            # findings for the design as it is now. The UI offers a fresh review for the newer version.
            rules = (await reviewer.review(project.read("design", DesignModel), requirements, semantic=False)).findings
            current = [f.model_copy(update={"status_note": f"{f.status_note} Reviewed design v{version}; the design is "
                                                           f"now v{now}."}) for f in current]
        report = ReviewReport(findings=rules + current, summary=report.summary, coverage=report.coverage,
                              ai_design_version=version, ai_reviewed_at=time.time(),
                              closed=closed + [f for f in (previous.closed if previous else [])][:40], reconciled=counts)
        written = project.write("review", report, agent="reviewer", summary=f"AI re-review of design v{version}")
        self._publish(project, {"type": "artefact", "artefact": "review", "version": written})
        parts = [f"{v} {k.replace('_', ' ')}" for k, v in counts.items() if v]
        reviewer.say(f"AI re-review of design v{version}: " + (", ".join(parts) if parts else "no AI findings") + ". "
                     "Resolved means the reviewer judged it resolved; uncertain findings were not reported again but are "
                     "not confirmed fixed. A review without findings is not a guarantee that the design is correct."
                     + (f" The design changed to v{now} meanwhile: re-run the review for it." if now != version else "")
                     + " The design itself was not changed.",
                     kind="review", payload={"counts": {s: sum(f.severity == s for f in report.findings)
                                                        for s in ("error", "warning", "info")},
                                             "reconciled": counts, "ai_design_version": version})

    def fix_design_issues(self, project_id: str, group_keys: list[str]) -> None:
        project = self.store.get(project_id)
        quality = self.design_quality(project)
        groups = [g for g in (quality.groups if quality else []) if g.key in group_keys]
        if not groups:
            raise KeyError("no matching problem")
        if all(g.fix_unchanged for g in groups):
            raise SuggestionError("The Architect already returned this design unchanged for these problems. Asking again "
                                  "would repeat the same AI call; describe the fix in your own words, or change the design.")
        self._launch(project_id, "fixing design issues", lambda p: self._fix_design_issues(p, groups),
                     phase="design")

    async def _fix_design_issues(self, project: Project, groups: list) -> None:
        """One targeted Architect revision for the chosen root causes, then safe repairs and a rule re-check."""
        requirements = project.read("requirements", RequirementsDoc)
        design = project.read("design", DesignModel)
        old_review = project.read("review", ReviewReport)
        architect = Architect(self._context(project))
        instruction = fix_instruction(groups)
        revision = await architect.revise(design, requirements, instruction, self._toolbox(project, "architect", 2))
        revised, repairs = auto_repair(revision.design, requirements, previous=design,
                                       change_note=revision.change_summary)
        if not any(design_diff(design, revised).values()):
            # Nothing changed, so nothing is resolved: no new version, findings keep their severity, and the attempt is
            # remembered so the same call is not offered again for this version.
            if old_review is not None:
                version = project.meta().versions.get("design", 0)
                old_review.unchanged_fixes = {**old_review.unchanged_fixes, **{g.key: version for g in groups}}
                project.write("review", old_review, agent="reviewer", summary="The Architect's fix changed nothing")
                self._publish(project, {"type": "artefact", "artefact": "review"})
            self._say(project, "system", "The Architect returned the design unchanged, so the chosen problem"
                      + ("s are" if len(groups) > 1 else " is") + " not resolved and no new version was saved. "
                      "Asking again would repeat the same call: describe the fix in your own words under Review & refine, "
                      "or approve with a recorded override if the finding does not apply.",
                      kind="notice", payload={"still_open": sorted(g.key for g in groups), "unchanged": True})
            self._phase(project, "design", "review", "The Architect's fix changed nothing")
            return
        await self._save_design(project, revised, agent="architect", summary=f"Targeted fix: {revision.change_summary}")
        architect.say(revision.change_summary, kind="changes",
                      payload={"artefact": "design", "diff": design_diff(design, revised)})
        if repairs:
            self._say_repairs(project, repairs, "in the Architect's revision")
        surprises = unrequested_changes(design, revised, instruction)
        if surprises["removed"]:
            self._say(project, "system", "The revision also **removed** " + ", ".join(
                f"`{s}`" for s in surprises["removed"]) + ", which the chosen problems did not mention.",
                kind="notice", payload={"removed": surprises["removed"]})
        findings, coverage = check_design(revised, requirements)
        targeted = {g.key for g in groups}
        still = targeted & {g.key for g in group_findings(findings, revised)}
        addressed = [f for f in (old_review.findings if old_review else [])
                     if f.source == "llm" and f"ai-review:{f.id}" in targeted]
        untouched = [f for f in (old_review.findings if old_review else [])
                     if f.source == "llm" and f"ai-review:{f.id}" not in targeted]
        report = ReviewReport(findings=findings + _carried_over(untouched + addressed, targeted,
                                                                project.meta().versions.get("design", 0)),
                              summary=_rule_summary(findings), coverage=coverage,
                              ai_design_version=old_review.ai_design_version if old_review else 0,
                              ai_reviewed_at=old_review.ai_reviewed_at if old_review else 0.0,
                              closed=old_review.closed if old_review else [])
        version = project.write("review", report, agent="reviewer", summary=report.summary)
        self._publish(project, {"type": "artefact", "artefact": "review", "version": version})
        rule_targets = [k for k in targeted if not k.startswith("ai-review:")]
        text = "Re-checked after the Architect's fix: "
        text += (f"{len(rule_targets) - len(still)} of {_count(rule_targets, 'rule problem')} resolved"
                 if rule_targets else "rule checks ran")
        text += f"; still open: {', '.join(sorted(still))}." if still else "."
        if addressed:
            text += (" AI-review findings the Architect addressed are not re-checked automatically (that would cost "
                     "another AI review); they stay visible as warnings.")
        self._say(project, "system", text, kind="notice", payload={"still_open": sorted(still)})
        self._phase(project, "design", "review", "Changed; review again")
        self._phase(project, "refinement", "active", f"{sum(f.severity == 'error' for f in findings)} errors")

    async def _save_design(self, project: Project, design: DesignModel, *, agent: str, summary: str) -> int:
        version = project.write("design", design, agent=agent, summary=summary)
        meta = project.meta()
        meta.basis["design"] = meta.versions.get("requirements", 0)
        project.save_meta(meta)
        if agent != "maintainer":  # a design updated from the code keeps the code it came from
            self._mark_stale(project, ["code", "tests", "deploy"], "The design changed")

        views = render_views(design)
        results = await asyncio.gather(*(self.renderer.render(view.source) for view in views))
        keep, problems = set(), []
        for view, result in zip(views, results):
            stem = f"design/diagrams/{view.name}"
            project.write_file(f"{stem}.puml", view.source)
            keep.add(f"{stem}.puml")
            if result.svg is not None:
                project.write_file(f"{stem}.svg", result.svg)
                keep.add(f"{stem}.svg")
            if result.error:
                line = f" (line {result.error_line})" if result.error_line else ""
                problems.append(f"{view.title}: {result.error}{line}")
        for path in list(project.manifest()):
            if path.startswith("design/diagrams/") and path not in keep:
                project.remove_file(path)
        if problems:
            self._say(project, "system", "Some diagrams could not be rendered:\n"
                      + "\n".join(f"- {p}" for p in problems), kind="error")
        self._publish(project, {"type": "artefact", "artefact": "design", "version": version, "agent": agent})
        # Every new design version is compared with the code at once (deterministic, no AI), so Maintenance never
        # shows a drift result computed for an older design as if it were current.
        self._scan_drift(project, quiet=True)
        return version

    # --- P7 (first step): carry requirement changes into the design -----------

    async def _propagate(self, project: Project) -> None:
        try:
            await self._propagate_run(project)
        except Exception:
            if project.meta().phases["design"].status == "active":
                self._phase(project, "design", "failed", "Carrying the requirement changes into the design failed")
            raise

    async def _propagate_run(self, project: Project) -> None:
        meta = project.meta()
        requirements = project.read("requirements", RequirementsDoc)
        design = project.read("design", DesignModel)
        if requirements is None or design is None:
            self._say(project, "system", "There is nothing to propagate yet.", kind="notice")
            return
        basis = meta.basis.get("design", 0)
        old = project.version("requirements", basis, RequirementsDoc) if basis else None
        diff = requirements_diff(old, requirements)
        if not any(diff.values()):
            self._phase(project, "design", "review", "Up to date with the requirements")
            self._phase(project, "refinement", "active", "")
            return

        description = describe_requirements_diff(diff, old, requirements)
        self._say(project, "system", f"Carrying the requirement changes into the design:\n{description}",
                  kind="handoff", payload={"to": "architect", "diff": diff})
        self._phase(project, "design", "active", "Updating the design")
        architect = Architect(self._context(project))
        revision = await architect.revise(design, requirements, (
            "The requirements changed since this design was made:\n" + description
            + "\nUpdate the design so it realizes the current requirements. "
            "Remove elements that only served removed requirements."
        ))
        await self._save_design(project, revision.design, agent="architect",
                                summary=f"Propagated requirement changes: {revision.change_summary}")
        architect.say(revision.change_summary, kind="changes",
                      payload={"artefact": "design", "diff": design_diff(design, revision.design)})
        await self._review(project, auto_fix=True)
        self._phase(project, "design", "review", "Updated after a requirements change")

    # --- routing of free-form developer messages -------------------------------

    async def _message(self, project: Project, text: str, context: dict[str, Any] | None = None) -> None:
        """One chat message: validated focus, deterministic guards, one routing call, then either a grounded
        explanation (read-only evidence) or a reviewable proposal. Nothing is approved or applied from here."""
        focus = self.resolve_focus(project, context)
        self._say(project, "developer", text, payload={"context": focus.as_payload()} if focus.as_payload() else None)
        text = redact(text)
        meta = project.meta()
        phase = "requirements" if meta.phases["requirements"].status != "approved" else "design"

        # Guards that need no AI call. An approval request never approves: it names the exact control.
        if is_approval_request(text):
            reply, payload = self.approval_guidance(project, text)
            self._say(project, "coordinator", reply, payload=payload)
            return
        if is_secret_request(text):
            self._say(project, "coordinator", "Wingman does not give credentials to its agents, so the Assistant cannot see "
                      "or reveal API keys, tokens, passwords or environment variables. Provider keys are configured "
                      "on the server (see the README); Activity & Budget shows which models are used.",
                      payload={"mode": "scope"})
            return
        if is_shell_request(text):
            self._say(project, "coordinator", "The Assistant does not run commands. What Wingman can run, it runs in "
                      "isolated sandboxes through dedicated controls: **Run & Preview** runs the generated application's "
                      "own commands, **P5 Run tests** runs the test suite, **P6 Run deployment checks** builds and starts "
                      "the container. I can explain any of their results.", payload={"mode": "scope"})
            return

        if not project.exists("requirements"):
            # Still clarifying: keep the note so the draft takes it into account.
            meta.description += f"\n\nAdditional note from the developer: {text}"
            project.save_meta(meta)
            RequirementsAnalyst(self._context(project)).say(
                "Noted. I'll take that into account when I draft the requirements.")
            return

        decision = await Coordinator(self._context(project)).route(phase, text, self.routing_context(project, focus))
        rid = focus.requirement_id
        if rid and decision.intent == "change":
            decision = decision.model_copy(update={"target": "analyst"})  # the requirement belongs to the Analyst
        self._publish(project, {"type": "activity", "agent": "coordinator",
                                "text": f"Routed as a {decision.intent} ({decision.topic})"})

        if decision.intent == "approve":
            reply, payload = self.approval_guidance(project, text)
            self._say(project, "coordinator", reply, payload=payload)
        elif decision.intent == "unclear":
            self._say(project, "coordinator", decision.clarification or "I am not sure what you mean. Could you say which "
                      "artefact it is about (a requirement, a class, a file, a test, a change request) and whether you "
                      "want an explanation or a change?", payload={"mode": "clarification"})
        elif decision.intent == "out_of_scope":
            self._say(project, "coordinator", "That is outside what Wingman's Assistant does. It explains and changes this "
                      "project: requirements, design, code, tests, deployment, maintenance and change requests.",
                      payload={"mode": "scope"})
        elif decision.intent == "other":
            self._say(project, "coordinator", "You can ask about anything in this project (it answers from the project's "
                      "real artefacts) or describe a change (it comes back as a proposal you review).",
                      payload={"mode": "scope"})
        elif decision.intent == "change":
            await self._chat_change(project, text, decision, focus)
        else:
            await self._chat_question(project, text, decision, focus, phase)

    async def _chat_change(self, project: Project, text: str, decision: Any, focus: Any) -> None:
        parts = [r.strip() for r in decision.requests if r.strip()]
        if len(parts) > 1:
            # Several independent changes are never merged into one operation.
            self._say(project, "coordinator", "Your message asks for several independent changes:\n"
                      + "\n".join(f"{n}. {p}" for n, p in enumerate(parts, 1))
                      + "\n\nEach becomes its own reviewable proposal. Send them one at a time, starting with the one "
                      "you want first. Nothing was changed.", payload={"mode": "clarification", "requests": parts})
            return
        rid = focus.requirement_id
        if self._downstream_exists(project):
            # Once a design is approved, a change can reach code and tests: it becomes a ChangePlan with an impact
            # preview and explicit approvals instead of an immediate edit (also for a requirement in focus).
            # A direct source edit, a bug or a test request is recognised from the developer's own words
            # (deterministic), so it is not turned into a design change.
            intent = classify_change(text)
            if intent.kind in ("edit", "bug", "tests", "code") and intent.confidence != "low":
                kind, request = intent.kind, text
            else:
                kind, request = ("requirement" if decision.target == "analyst" else "design"), decision.restated
            if rid and rid not in request:
                request = f"{rid}: {request}"
            plan = self._new_plan(project, kind, request, "chat")
            plan.intent_reason = intent_note(intent, kind)
            if kind == "edit" and focus.file and not intent.files:
                plan.file_hint = focus.file
            self._save_plan(project, plan)
            self._say(project, "coordinator", f"This change can affect approved work, so I opened **{plan.id}** in the "
                      "Change Studio. The agents analyse its impact now; nothing is applied until you approve.",
                      kind="notice", payload={"change_id": plan.id, "mode": "proposal"})
            await self._analyze_change(project, plan.id)
        elif decision.target == "analyst":
            if rid:
                await self._assist_suggest(project, rid, decision.restated)
            else:
                await self._propose_revision(project, decision.restated)
        elif not project.exists("design"):
            self._say(project, "coordinator", "There is no design yet. Approve the requirements first; "
                      "the Architect then creates the design.", kind="notice")
        else:
            await self._propose_design_change(project, decision.restated)

    async def _chat_question(self, project: Project, text: str, decision: Any, focus: Any, phase: str) -> None:
        topic = decision.topic
        if focus.requirement_id and topic in ("none", "requirements"):
            topic = "requirements"
        elif focus.view == "preview" and topic in ("none", "runtime", "deploy", "project"):
            topic = "runtime"
        elif topic == "none":
            topic = VIEW_TOPIC.get(focus.view or "", "requirements" if phase == "requirements" else "design")
        if topic == "runtime" and focus.view != "preview":
            topic = "deploy"   # the live session state is shared only when the question is asked on Run & Preview
        evidence = self.gather_evidence(project, topic, focus, text)
        agent = self._assistant_agent(TOPIC_AGENT.get(topic, "architect"), project)
        question = text if decision.restated.strip().lower() == text.strip().lower() else \
            f"{text}\n(Interpreted with the conversation as: {decision.restated})"
        answer = await agent.answer_with_evidence(question, "\n".join(e.render() for e in evidence),
                                                  self.chat_history(project), focus.describe())
        agent.say(answer, payload={"mode": "explanation", "topic": topic, "context": focus.as_payload(),
                                   "sources": [e.title for e in evidence if e.available],
                                   "missing": [e.title for e in evidence if not e.available]})

    def _assistant_agent(self, name: str, project: Project):
        from .agents.developer import Developer
        from .agents.tester import Tester
        cls = {"analyst": RequirementsAnalyst, "architect": Architect, "engineer": Developer, "tester": Tester,
               "devops": DevOps, "coordinator": Coordinator}.get(name, Architect)
        return cls(self._context(project))

    def _downstream_exists(self, project: Project) -> bool:
        return project.meta().phases["design"].status == "approved" or project.exists("code")

    async def _approve(self, project: Project, phase: str, override: str | None = None) -> None:
        meta = project.meta()
        if phase == "requirements":
            if not project.exists("requirements"):
                self._say(project, "system", "There are no requirements to approve yet.", kind="notice")
                return
            version = meta.versions["requirements"]
            meta.approved_versions["requirements"] = version
            project.save_meta(meta)
            self._phase(project, "requirements", "approved", f"Version {version} approved")
            self._say(project, "system", f"Requirements v{version} approved.", kind="approval")
            if not project.exists("design"):
                await self._generate_design(project)
            elif project.meta().phases["design"].status == "stale":
                await self._propagate(project)
        elif phase in ("design", "refinement"):
            if not project.exists("design"):
                self._say(project, "system", "There is no design to approve yet.", kind="notice")
                return
            if meta.phases["design"].status in ("active", "failed", "locked") and not override:
                self._say(project, "system", f"The design cannot be approved while it is {meta.phases['design'].status}: "
                          "it was not (completely) generated and reviewed. Approve the requirements again to retry, or "
                          "approve with an explicit override reason.", kind="notice")
                return
            if meta.phases["requirements"].status != "approved" and not override:
                self._say(project, "system", "The requirements changed and are not approved. Approve them first, so the "
                          "design (and later the code) implements approved requirements, or approve with an explicit "
                          "override reason.", kind="notice")
                return
            if meta.phases["design"].status == "stale":
                self._say(project, "system", "The design is out of date with the requirements. Approve the "
                          "requirements first so the changes are carried into the design.", kind="notice")
                return
            review = project.read("review", ReviewReport)
            blocking = review.errors if review else []
            if blocking and not override:
                self._say(project, "system", f"The Design Reviewer reports {len(blocking)} blocking issue(s). Fix them (ask the "
                          "Architect in the chat), or approve with an explicit override reason; the reason is recorded.",
                          kind="notice", payload={"findings": [f.model_dump() for f in blocking]})
                return
            if blocking:
                self._record_change(project, "override", f"Approved the design with {len(blocking)} blocking review "
                                    f"finding(s): {override}")
            version = meta.versions["design"]
            meta.approved_versions["design"] = version
            project.save_meta(meta)
            self._phase(project, "design", "approved", f"Version {version} approved")
            self._phase(project, "refinement", "approved", "Design approved")
            manifest = self._manifest(project)
            if manifest is None:
                self._phase(project, "code", "active", "Ready to generate code")
                self._say(project, "system", f"Design v{version} approved. The Developer can generate the code now "
                          "(Code tab).", kind="approval")
            else:  # code already exists: it only needs work if it was built from an older design
                await self._continue_after_design_approval(project, manifest, version)
        elif phase == "code":
            self._approve_code(project, override)
        elif phase == "tests":
            self._approve_tests(project, override)
        elif phase == "deploy":
            self._approve_deploy(project)
        else:
            self._say(project, "system", f"The {phase} phase cannot be approved yet.", kind="notice")

    # --- plumbing ----------------------------------------------------------------

    def _context(self, project: Project) -> AgentContext:
        return AgentContext(
            project=project,
            router=self.router,
            emit=lambda event: self._publish(project, event),
            say=lambda agent, text, kind="text", payload=None: self._say(project, agent, text, kind=kind,
                                                                         payload=payload),
            on_llm_event=self._llm_sink(project),
            scope=self._scope(project),
        )

    def _toolbox(self, project: Project, agent: str, max_steps: int = 4) -> "Toolbox":
        """The permitted read-only tools of one agent for one investigation, wired to the existing services."""
        from .tools.registry import ToolContext, Toolbox
        ctx = ToolContext(project=project, trace=lambda: self.trace_of(project),
                          test_analysis=lambda: self.test_analysis(project), sources=lambda: self._sources(project))
        return Toolbox(agent=agent, ctx=ctx, emit=lambda e: self._publish(project, e), max_steps=max_steps)

    def budget_limits(self, project: Project) -> BudgetLimits:
        return BudgetLimits.from_dict(project.meta().budget, self.settings.budget)

    def llm_cache(self, project: Project) -> LLMCache | None:
        return LLMCache(project.internal / "llm-cache") if self.settings.llm_cache else None

    def _scope(self, project: Project) -> CallScope:
        """Budget and cache for every AI call made inside the current operation of this project."""
        operation = self._ops.get(project.id) or OperationState(op_id="direct", label="direct")

        def totals() -> ProjectTotals:
            cost = project.meta().cost
            return ProjectTotals(calls=cost.calls, tokens=cost.input_tokens + cost.output_tokens, usd=cost.usd)

        return CallScope(limits=self.budget_limits(project), operation=operation, totals=totals,
                         cache=self.llm_cache(project), fresh=operation.fresh, fallback=self._fallback_grant(project))

    def _fallback_grant(self, project: Project):
        """The project's fallback policy for this operation (llm/fallback.py). Consent ("ask") is one-time."""
        from .llm.fallback import FallbackGrant
        meta = project.meta()
        cfg = None if self.settings.force_mock else self.settings.fallback
        consent = meta.fallback_consent or {}
        return FallbackGrant(config=cfg, policy=meta.fallback_policy if cfg else "disabled",
                             consented=bool(cfg and consent.get("model") == cfg.model),
                             on_used=lambda used: self._say(
                                 project, "system", f"The primary model could not take this step ({used['reason'].replace('_', ' ')}); "
                                 f"**{used['model']}** answered instead, as this project allows. Its answer was validated "
                                 "against the same schema.", kind="notice", payload={"fallback": used}))

    def _publish(self, project: Project, event: dict[str, Any]) -> None:
        op = self._ops.get(project.id)
        event = {"id": uuid.uuid4().hex[:10], "ts": time.time(), **({"op": op.op_id} if op else {}), **event}
        if event["type"] in _PERSISTED_EVENTS:
            project.append_event(event)
        self.bus.publish(project.id, event)

    def _say(self, project: Project, agent: str, text: str, *, kind: str = "text",
             payload: dict[str, Any] | None = None) -> None:
        role = agent if agent in ("developer", "system") else "agent"
        message = {"id": uuid.uuid4().hex[:10], "ts": time.time(), "role": role, "agent": agent,
                   "kind": kind, "text": text, "payload": payload or {}}
        project.append_chat(message)
        self.bus.publish(project.id, {"type": "chat", "message": message})

    def _phase(self, project: Project, phase: str, status: str, note: str = "") -> None:
        meta = project.meta()
        meta.phases[phase] = PhaseState(status=status, updated_at=time.time(), note=note)
        project.save_meta(meta)
        self._publish(project, {"type": "phase", "phase": phase, "status": status, "note": note})

    def _llm_sink(self, project: Project) -> Callable[[dict[str, Any]], None]:
        def sink(event: dict[str, Any]) -> None:
            if event.get("status") == "ok":
                meta = project.meta()
                meta.cost.calls += 1
                meta.cost.input_tokens += event.get("input_tokens", 0)
                meta.cost.output_tokens += event.get("output_tokens", 0)
                meta.cost.usd += event.get("cost_usd", 0.0)
                meta.cost.uncertain = meta.cost.uncertain or not event.get("cost_known", True)
                project.save_meta(meta)
                event = {**event, "total_usd": round(meta.cost.usd, 4)}
            elif event.get("status") == "cached":
                meta = project.meta()
                meta.cost.cached += 1
                project.save_meta(meta)
            self._publish(project, event)
        return sink

    def _context_summary(self, project: Project, meta: ProjectMeta) -> str:
        lines = ["Phases: " + ", ".join(f"{name}={state.status}" for name, state in meta.phases.items())]
        requirements = project.read("requirements", RequirementsDoc)
        if requirements:
            lines.append("Requirements: " + "; ".join(f"{r.id} {r.title}" for r in requirements.requirements))
        design = project.read("design", DesignModel)
        if design:
            lines.append("Use cases: " + "; ".join(f"{u.id} {u.name}" for u in design.use_cases))
            lines.append("Classes: " + ", ".join(c.name for c in design.classes))
        for message in project.chat()[-5:-1]:
            lines.append(f"{message.get('agent') or message['role']}: {message['text'][:300]}")
        return "\n".join(lines)


def _unique_ids(doc: RequirementsDoc, start: int = 0) -> RequirementsDoc:
    """Repair duplicate or malformed requirement ids without touching valid ones."""
    next_number = max(start, highest_number([r.id for r in doc.requirements], "REQ") + 1)
    seen: set[str] = set()
    fixed = []
    for req in doc.requirements:
        if req.id in seen or not re.fullmatch(r"REQ-\d+", req.id):
            req = req.model_copy(update={"id": f"REQ-{next_number}"})
            next_number += 1
        seen.add(req.id)
        fixed.append(req)
    return doc.model_copy(update={"requirements": fixed})


def _diff_phrase(diff: dict[str, list[str]]) -> str:
    parts = [f"{verb} {', '.join(ids)}" for verb, ids in
             (("added", diff["added"]), ("changed", diff["changed"]), ("removed", diff["removed"])) if ids]
    return "; ".join(parts)


def _design_summary(design: DesignModel) -> str:
    return (
        f"I created the design for **{design.system_name}** ({design.architecture_style}): "
        f"{len(design.use_cases)} use cases, {len(design.classes)} classes, "
        f"{len(design.sequences)} sequence diagrams, {len(design.components)} components and "
        f"{len(design.decisions)} recorded design decisions."
    )


def _review_text(report: ReviewReport, counts: dict[str, int], groups: list | None = None) -> str:
    """A short conversational summary; the findings themselves live in the Review tab (one source of truth)."""
    if not counts["error"] and not counts["warning"]:
        return "The design passed all checks. Ask the Architect about anything, or say what to change."
    groups = groups or []
    blocking = [g for g in groups if g.severity == "error"]
    if blocking:
        head = f"The design has {_count(counts['error'], 'blocking issue')}"
        if len(blocking) != counts["error"]:
            head += f" with {_count(blocking, 'root cause')}"
        head += "."
        if len(blocking[0].finding_ids) > 1:
            head += f" Most come from one cause: **{blocking[0].title}** ({len(blocking[0].finding_ids)} findings)."
    else:
        head = (f"No blocking issues; {_count(counts['warning'], 'warning')} and {_count(counts['info'], 'note')} "
                "to consider.")
    return head + " I've grouped everything by cause in the **Review** tab, with the fixes that are available."


def _count(items: Any, word: str) -> str:
    n = items if isinstance(items, int) else len(items)
    return f"{n} {word}{'' if n == 1 else 's'}"


def _rule_summary(findings: list) -> str:
    errors = sum(f.severity == "error" for f in findings)
    warnings = sum(f.severity == "warning" for f in findings)
    if not errors and not warnings:
        return "All rule-based checks passed."
    return f"Rule-based checks: {errors} error(s), {warnings} warning(s)."


LEGACY_NOTE = " (reported before the fix; not re-checked)"


def _carried_over(findings: list, sent: set[str], version: int) -> list:
    """AI-review findings stay visible after a design revision; they are not re-checked (that would cost another
    review). Only a finding that was actually sent to the Architect becomes "revised" (an error is shown as a warning:
    neither hidden nor still blocking). The others stay open, marked as reported for an earlier design version."""
    out = []
    for f in findings:
        if f.status == "accepted":
            out.append(f)
        elif f"ai-review:{f.id}" in sent:
            out.append(f.model_copy(update={"status": "revised", "severity": "warning" if f.severity == "error" else f.severity,
                                            "status_note": f"The Architect revised the design for this (design v{version}). "
                                                           "Not re-checked: that needs a new AI review."}))
        else:
            out.append(f.model_copy(update={"status_note": f.status_note or f"Reported for an earlier design version; "
                                                                           f"not re-checked since v{version}."}))
    return out


def _normalise_legacy(f):
    """Reports written before finding states existed carried a text note instead. It did not say whether the finding
    was actually sent to the Architect, so it is read as open, with the honest note."""
    if f.source == "llm" and f.message.endswith(LEGACY_NOTE):
        return f.model_copy(update={"message": f.message[: -len(LEGACY_NOTE)],
                                    "status_note": f.status_note or "Reported before a later design revision; not re-checked."})
    return f
