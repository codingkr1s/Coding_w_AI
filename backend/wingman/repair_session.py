"""P5: "Fix failing tests with AI", one bounded, recorded repair session.

    Run tests -> Fix failing tests with AI -> watch the progress -> approve a validated repair -> tests run again
    -> the session continues with the remaining failures -> ... -> all green, or a clear list of what is left and why.

The session works on ONE failure group at a time (shared causes first): it gives the Tester the complete source on the
failing path, builds a small candidate (targeted edits, checked before anything runs), validates it on an isolated copy
against the current run, and only a validated improvement reaches the developer. A regressing or useless candidate is
rejected automatically and recorded; the next attempt for that group receives it as feedback (a different, narrower
question, never the same call repeated). Ambiguous requirements become a focused question for the developer instead of
a weakened test. Every loop is bounded (attempts per group, diagnoses and applied repairs per session, the operation's
AI budget), and the project is written only through the existing apply path after an explicit approval.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from .agents.tester import Tester
from .llm.budget import BudgetExceededError
from .models.code import (GroupRepair, Proposal, RepairAttempt, RepairLogEntry, RepairSession, TestReport)
from .models.testing import FailureGroup
from .store import Project
from .tools import patching
from .tools import repair_validation as repair_tools

MAX_GROUP_ATTEMPTS = 2          # per failure group and session: a first candidate and one narrower retry
MAX_SESSION_DIAGNOSES = 12      # AI diagnoses per session (each also bounded by the operation's AI budget)
MAX_SESSION_APPLIES = 8         # validated repairs applied within one session before it stops for a review
INVESTIGATE_STEPS = 2           # tool lookups per diagnosis (the complete source on the failing path is given anyway)
DIAGNOSABLE = ("application", "assertion", "test_quality", "unknown")
_SHARING = {"shared": 0, "probable": 1, "individual": 2}
_CATEGORY = {"application": 0, "assertion": 1, "test_quality": 2, "unknown": 3}

STEP_TEXT = {
    "analyzing": "Analyzing failures",
    "investigating": "Investigating root cause",
    "generating": "Generating targeted repair",
    "validating": "Validating on an isolated copy",
    "regression_retry": "Regression detected: trying a safer approach",
    "awaiting_approval": "Validated improvement: awaiting your approval",
    "running_tests": "Running the test suite",
    "completed": "Completed",
    "partial": "Partially resolved",
    "blocked": "Blocked",
    "stopped": "Stopped",
}

DECISION_TEXT = {
    "code": ("The developer decided: the test's expectation is what the requirement means. Fix the application code; "
             "do not change the test."),
    "tests": ("The developer decided: the application's behaviour is what the requirement means. Correct the test so "
              "it checks the requirement as the application implements it. Keep every requirement and criterion "
              "marker and every check the requirement asks for."),
}


def _counts(report: TestReport | None) -> dict[str, int]:
    if report is None:
        return {}
    failed = sum(c.outcome in ("failed", "error") for c in report.cases)
    return {"passed": sum(c.outcome == "passed" for c in report.cases), "failed": failed, "total": len(report.cases)}


def priority(groups: list[FailureGroup]) -> list[FailureGroup]:
    """Shared causes first (one repair may fix several tests), then larger groups, application errors first."""
    return sorted(groups, key=lambda g: (_SHARING.get(g.sharing, 2), -len(g.test_ids), _CATEGORY.get(g.category, 9), g.key))


class RepairSessionMixin:
    # --- entry points ------------------------------------------------------------------------------------------------

    def fix_failing_tests(self, project_id: str, group_keys: list[str] | None = None, decision: str | None = None) -> None:
        if decision and decision not in DECISION_TEXT:
            raise ValueError("decision must be 'code' or 'tests'")
        if decision and not group_keys:
            raise ValueError("a decision answers the question of one failure group")
        self._launch(project_id, "fixing failing tests",
                     lambda p: self._fix_failing_tests(p, list(group_keys or []), decision), phase="tests")

    def stop_repair(self, project_id: str) -> None:
        """Stop the session after the current step (a running AI call or validation is finished, never cut off)."""
        project = self.store.get(project_id)
        session = project.read("repair_session", RepairSession)
        if session is None or session.status not in ("running", "awaiting_approval"):
            raise ValueError("No repair session is running.")
        if self.is_busy(project_id):
            self._repair_stops().add(project_id)
            return
        self._repair_finish(project, session, "stopped", "Stopped by you. Nothing unapproved was applied.")

    def repair_session(self, project: Project) -> RepairSession | None:
        return project.read("repair_session", RepairSession)

    # --- the session -------------------------------------------------------------------------------------------------

    async def _fix_failing_tests(self, project: Project, group_keys: list[str], decision: str | None) -> None:
        self._repair_stops().discard(project.id)
        existing = project.read("repair_session", RepairSession)
        if existing is not None and existing.status == "awaiting_approval" and existing.pending_proposal and not group_keys:
            pending = project.read("proposal", Proposal)
            if pending is not None and pending.id == existing.pending_proposal and pending.status == "validated":
                self._say(project, "system", "A validated repair is waiting for your decision in the **Tests** tab. "
                          "Apply or reject it; the session then continues with the remaining failures.", kind="notice")
                return
        report = project.read("testrun", TestReport)
        if report is None or not report.cases:
            self._say(project, "system", "Run the tests first; there are no results to repair.", kind="notice")
            return
        session = RepairSession(id=uuid.uuid4().hex[:8], started_at=time.time(), only_groups=group_keys,
                                code_version=project.meta().versions.get("code", 0))
        self._repair_step(project, session, "analyzing", "Checking that the test results belong to the current code")
        if not self._currency(project, report).valid:
            # Repairs are judged against a baseline: it must be a real run of the code as it is now.
            self._repair_step(project, session, "running_tests", "The last run is out of date; running the suite first")
            report = await self._run_tests(project)
        session.before = _counts(report)
        session.after = dict(session.before)
        await self._repair_loop(project, session, decision)

    async def _continue_repair(self, project: Project, proposal: Proposal) -> None:
        """After the developer applied a validated repair of the session (and the suite ran again): continue."""
        session = project.read("repair_session", RepairSession)
        if session is None or session.id != proposal.session_id or session.status != "awaiting_approval":
            return
        for g in session.groups:
            if proposal.id in {a.proposal_id for a in g.attempts}:
                g.status, g.reason = "applied", f"Repair {proposal.id} applied with your approval."
        session.applied += 1
        session.pending_proposal = ""
        report = project.read("testrun", TestReport)
        now = _counts(report)
        failing_before = session.after.get("failed", 0)
        session.after = now
        session.status = "running"
        self._repair_step(project, session, "running_tests", f"The full suite ran again after the repair: "
                          f"{now.get('failed', 0)} failing (before: {failing_before}).")
        if now.get("failed", 0) >= failing_before and not (report and report.ok):
            self._repair_finish(project, session, "blocked",
                         f"The applied repair did not reduce the failing tests in the full run ({failing_before} -> "
                         f"{now.get('failed', 0)}). Stopped so you can look; Repair history can restore the files.")
            return
        if session.applied >= MAX_SESSION_APPLIES:
            self._repair_finish(project, session, "partial", f"{session.applied} repairs were applied in this session; "
                         "stopped for a review. Start the fix again to continue.")
            return
        await self._repair_loop(project, session, None)

    async def _repair_loop(self, project: Project, session: RepairSession, decision: str | None) -> None:
        while True:
            if project.id in self._repair_stops():
                self._repair_stops().discard(project.id)
                self._repair_finish(project, session, "stopped", "Stopped by you. Nothing unapproved was applied.")
                return
            report = project.read("testrun", TestReport)
            session.after = _counts(report)
            session.code_version = project.meta().versions.get("code", 0)
            if report is not None and report.ok:
                self._repair_finish(project, session, "completed", "All tests pass in a real run.")
                return
            analysis = self.test_analysis(project)
            groups = analysis.groups if analysis else []
            self._sync_groups(session, groups)
            todo = [g for g in priority([g for g in groups if g.category in DIAGNOSABLE])
                    if (not session.only_groups or g.key in session.only_groups)
                    and self._group(session, g).status == "pending"]
            if not todo:
                self._repair_finish(project, session, None, "")
                return
            if session.diagnoses >= MAX_SESSION_DIAGNOSES:
                self._repair_finish(project, session, "partial", f"The session used its {MAX_SESSION_DIAGNOSES} AI diagnoses.")
                return
            outcome = await self._repair_group(project, session, todo[0], report, decision)
            decision = None                      # a decision answers one group's question
            if outcome in ("awaiting_approval", "stop"):
                return

    async def _repair_group(self, project: Project, session: RepairSession, group: FailureGroup, report: TestReport,
                            decision: str | None) -> str:
        gr = self._group(session, group)
        gr.status = "working"
        keys = [group.key]
        code_version = session.code_version
        design, requirements = self._inputs(project)
        failing_ids = set(group.test_ids)
        focused = report.model_copy(update={"cases": [c for c in report.cases
                                                      if c.outcome == "passed" or c.id in failing_ids]})
        failing = [c for c in focused.cases if c.id in failing_ids]
        sources = self._sources(project)
        manifest = self._manifest(project)
        source_paths = {f.path for f in manifest.files if f.kind == "source" and f.path.endswith(".py")} if manifest else set()
        shown = {p: t for p, t in sources.items() if p in source_paths}
        context = patching.repair_context(sources, failing, group.locations)
        evidence = (f"- {group.key} [{group.category}, {len(group.test_ids)} test(s), {group.certainty}, "
                    f"{group.sharing}]: {group.title}. {group.explanation}"
                    + "".join(f"\n    hint: {h}" for h in group.hints)
                    + "".join(f"\n    {l['role']}: {l['path']}{(' (' + l['symbol'] + ')') if l.get('symbol') else ''}"
                              for l in group.locations))
        prior, tried = self._prior_attempts(project, keys, code_version)
        tester = Tester(self._context(project))
        for attempt_no in range(MAX_GROUP_ATTEMPTS):
            if project.id in self._repair_stops():
                return self._stop_now(project, session)
            if session.diagnoses >= MAX_SESSION_DIAGNOSES:
                gr.status = "pending"
                return "next"
            strategy = f"decision:{decision}" if decision else ("first" if attempt_no == 0 and not prior else "narrower")
            feedback = "\n".join(x for x in [prior, *self._attempt_feedback(gr)] if x)
            self._repair_step(project, session, "investigating",
                       f"{group.title} ({len(group.test_ids)} test{'s' if len(group.test_ids) != 1 else ''})"
                       + (": retry with the rejected candidate as feedback" if feedback else ""), group.key)
            try:
                diag = await tester.diagnose(design, requirements, focused, self._toolbox(project, "tester", INVESTIGATE_STEPS),
                                             shown, analysis=evidence, context=context, feedback=feedback,
                                             decision=DECISION_TEXT.get(decision or "", ""),
                                             investigate_steps=INVESTIGATE_STEPS)
            except BudgetExceededError as e:
                gr.status = "pending"
                self._repair_finish(project, session, "partial", f"The AI budget is used up ({e}). Raise the budget or "
                             "continue later; nothing unapproved was applied.")
                return "stop"
            session.diagnoses += 1
            self._repair_step(project, session, "generating", f"{group.title}: {diag.classification.replace('_', ' ')}", group.key)
            cand = self._candidate(project, diag)
            attempt = RepairAttempt(strategy=strategy, classification=diag.classification, scope=cand.scope,
                                    files=sorted(cand.files))
            gr.attempts.append(attempt)
            if not cand.files:
                verdict = self._no_candidate(project, session, gr, diag, cand, attempt, keys, code_version)
                if verdict == "retry" and attempt_no + 1 < MAX_GROUP_ATTEMPTS:
                    continue
                if gr.status == "working":
                    gr.status, gr.reason = "unresolved", attempt.summary
                return "next"
            attempt.candidate_hash = patching.candidate_hash(cand.files)
            if attempt.candidate_hash in tried:
                attempt.outcome = "repeated_candidate"
                attempt.summary = "The Tester proposed a candidate that was already validated and rejected; not run again."
                continue
            tried.add(attempt.candidate_hash)
            targeted = failing_ids
            if diag.classification == "multiple_causes":
                targeted = repair_tools.cause_tests(diag.causes, cand.scope, failing) or failing_ids
            proposal = self._session_proposal(project, session, diag, cand, keys, code_version, strategy)
            attempt.proposal_id = proposal.id
            self._repair_step(project, session, "validating", f"{group.title}: running the suite with the candidate "
                       f"({', '.join(sorted(cand.files))})", group.key)
            await self._validate_proposal(project, proposal, targeted)
            proposal = project.read("proposal", Proposal) or proposal
            v = proposal.validation
            attempt.outcome = v.outcome if v else "not_validated"
            attempt.summary = v.summary if v else ""
            attempt.regressed = list(v.delta.regressed) if v else []
            attempt.fixed = list(v.delta.fixed) if v else []
            if v is not None and v.safe:
                gr.status = "awaiting_approval"
                session.pending_proposal = proposal.id
                session.status = "awaiting_approval"
                self._repair_step(project, session, "awaiting_approval",
                           f"{group.title}: {len(v.delta.fixed)} failing test(s) pass with the candidate, no regression. "
                           "Review and apply it in the Tests tab.", group.key)
                return "awaiting_approval"
            if v is not None and v.outcome in ("blocked", "not_comparable"):
                # Without a sandbox or a comparable baseline nothing can be validated: stop, never guess.
                gr.status, gr.reason = "blocked", v.summary
                self._repair_finish(project, session, "blocked", v.summary)
                return "stop"
            if proposal.status != "rejected":                 # no improvement: not useful, closed with the reason
                proposal.status = "rejected"
                proposal.rejected_reason = "Rejected automatically: " + (v.summary if v else "not validated")
                project.write("proposal", proposal, agent="tester", summary="rejected: no improvement")
                self._publish(project, {"type": "artefact", "artefact": "proposal"})
            self._repair_step(project, session, "regression_retry",
                       f"{group.title}: {attempt.summary} " + ("Trying a narrower change."
                                                              if attempt_no + 1 < MAX_GROUP_ATTEMPTS else ""), group.key)
        if gr.status == "working":
            last = gr.attempts[-1] if gr.attempts else None
            gr.status = "unresolved"
            gr.reason = (f"No safe repair after {len(gr.attempts)} attempt(s). " + (last.summary if last else "")).strip()
        return "next"

    def _repair_rejected(self, project: Project, proposal: Proposal) -> None:
        """The developer rejected the session's validated repair: the session pauses; a new start retries that group
        with the rejected candidate as feedback (a different question, never the same call)."""
        session = project.read("repair_session", RepairSession)
        if session is None or session.id != proposal.session_id:
            return
        for g in session.groups:
            if proposal.id in {a.proposal_id for a in g.attempts}:
                g.status, g.reason = "rejected", "You rejected the validated repair."
        session.pending_proposal = ""
        self._repair_finish(project, session, "stopped", "Paused: you rejected the validated repair. Start the fix again to "
                     "retry with a different approach, or continue with the other groups.")

    # --- pieces ------------------------------------------------------------------------------------------------------

    def _no_candidate(self, project: Project, session: RepairSession, gr: GroupRepair, diag, cand, attempt: RepairAttempt,
                      keys: list[str], code_version: int) -> str:
        """A diagnosis without an applicable change: a decision, a blocker, or a retry with the reason as feedback."""
        cls = diag.classification
        self._supersede_open(project)
        record = Proposal(id=uuid.uuid4().hex[:8], kind="test_fix", summary=diag.fix_summary, explanation=diag.explanation,
                          classification=cls, created_at=time.time(), group_keys=keys, code_version=code_version,
                          dropped=cand.dropped, causes=diag.causes, confidence=diag.confidence,
                          note=cand.note or "; ".join(cand.problems[:3]), session_id=session.id,
                          strategy=attempt.strategy, status="rejected",
                          rejected_reason="No applicable change: " + (cand.note or "; ".join(cand.problems[:3]) or cls))
        project.write("proposal", record, agent="tester", summary=f"{cls}: no applicable change"[:200])
        self._publish(project, {"type": "artefact", "artefact": "proposal"})
        attempt.proposal_id = record.id
        ambiguous = cls == "requirement_ambiguity" or any(c.classification == "requirement_ambiguity" for c in diag.causes)
        if ambiguous and not cand.problems:
            cause = next((c for c in diag.causes if c.classification == "requirement_ambiguity"), None)
            attempt.outcome = "needs_decision"
            attempt.summary = diag.explanation[:500]
            gr.status = "needs_decision"
            gr.reason = diag.explanation[:500]
            gr.question = ("Which reading of the requirement holds? "
                           + (f"The test expects: {cause.expected}. The application does: {cause.actual}. "
                              f"The requirement says: {cause.requirement_says}" if cause else diag.explanation[:400]))
            return "decided"
        if cls in ("environment", "design_inconsistency", "collection_error") and not cand.problems:
            attempt.outcome = "blocked"
            attempt.summary = diag.explanation[:500]
            gr.status = "blocked"
            gr.reason = {"environment": "The test environment, not the code: ",
                         "design_inconsistency": "The design contradicts the requirement: ",
                         "collection_error": "The test module cannot be imported: "}[cls] + diag.explanation[:400]
            return "decided"
        attempt.outcome = "invalid_candidate" if cand.problems else "no_fix"
        attempt.summary = ("The proposed change could not be applied safely: " + " ".join(cand.problems[:3])
                           if cand.problems else (cand.note or f"{cls.replace('_', ' ')}: no change proposed."))
        return "retry"

    def _session_proposal(self, project: Project, session: RepairSession, diag, cand, keys: list[str], code_version: int,
                          strategy: str) -> Proposal:
        self._supersede_open(project)
        proposal = Proposal(id=uuid.uuid4().hex[:8], kind="test_fix", summary=diag.fix_summary, explanation=diag.explanation,
                            classification=diag.classification, files=cand.files, diffs=cand.diffs, created_at=time.time(),
                            group_keys=keys, code_version=code_version, base_hashes=cand.base,
                            scope=repair_tools.scope_of(list(cand.files)), dropped=cand.dropped,  # type: ignore[arg-type]
                            causes=diag.causes, confidence=diag.confidence, note=cand.note, session_id=session.id,
                            strategy=strategy)
        project.write("proposal", proposal, agent="tester", summary=f"{diag.classification}: {diag.fix_summary}"[:200])
        self._publish(project, {"type": "artefact", "artefact": "proposal"})
        return proposal

    def _supersede_open(self, project: Project) -> None:
        previous = project.read("proposal", Proposal)
        if (previous is not None and previous.kind == "test_fix" and previous.status in ("proposed", "validated")
                and not previous.applied):
            previous.status = "superseded"
            project.write("proposal", previous, agent="tester", summary="superseded by the repair session")

    @staticmethod
    def _attempt_feedback(gr: GroupRepair) -> list[str]:
        out = []
        for a in gr.attempts:
            if a.outcome in ("", "improvement"):
                continue
            out.append(f"- This session, attempt '{a.strategy}' ({a.classification}, files {', '.join(a.files) or 'none'}): "
                       f"{a.outcome.replace('_', ' ')}. {a.summary}"
                       + (f" Regressed: {', '.join(a.regressed[:10])}." if a.regressed else ""))
        return out

    @staticmethod
    def _group(session: RepairSession, group: FailureGroup) -> GroupRepair:
        return next(g for g in session.groups if g.key == group.key)

    @staticmethod
    def _sync_groups(session: RepairSession, groups: list[FailureGroup]) -> None:
        """Current failure groups into the session; groups that disappeared from the latest run are resolved."""
        present = {g.key for g in groups}
        known = {g.key for g in session.groups}
        for g in groups:
            if g.key in known:
                continue
            status = "pending" if g.category in DIAGNOSABLE else "blocked"
            reason = "" if status == "pending" else (
                f"{g.title}: the tests could not run ({g.category}); fixing code would not help. {g.remediation}".strip())
            if session.only_groups and g.key not in session.only_groups:
                continue
            session.groups.append(GroupRepair(key=g.key, title=g.title, category=g.category, tests=list(g.test_ids),
                                              status=status, reason=reason))
        for gr in session.groups:
            if gr.key not in present and gr.status not in ("resolved", "applied"):
                gr.status, gr.reason = "resolved", "These tests pass in the latest real run."

    def _stop_now(self, project: Project, session: RepairSession) -> str:
        self._repair_stops().discard(project.id)
        for g in session.groups:
            if g.status == "working":
                g.status = "pending"
        self._repair_finish(project, session, "stopped", "Stopped by you. Nothing unapproved was applied.")
        return "stop"

    def _repair_finish(self, project: Project, session: RepairSession, status: str | None, detail: str) -> None:
        report = project.read("testrun", TestReport)
        if report is not None:
            session.after = _counts(report)
        session.blockers = [f"{g.title}: {g.status.replace('_', ' ')}. {g.reason}".strip()
                            for g in session.groups if g.status in ("unresolved", "needs_decision", "blocked", "rejected")]
        if status is None:
            if report is not None and report.ok:
                status, detail = "completed", "All tests pass in a real run."
            elif any(g.status in ("applied", "resolved") for g in session.groups) or session.applied:
                status = "partial"
            else:
                status = "blocked"
        if not detail:
            before, after = session.before.get("failed", 0), session.after.get("failed", 0)
            detail = (f"Failing tests: {before} -> {after}. " + (f"{len(session.blockers)} group(s) need attention."
                                                                  if session.blockers else ""))
        session.status = status  # type: ignore[assignment]
        session.pending_proposal = "" if status != "awaiting_approval" else session.pending_proposal
        self._repair_step(project, session, status, detail)
        self._say(project, "tester", f"**Fix failing tests: {STEP_TEXT.get(status, status).lower()}.** {detail}"
                  + ("\n\n" + "\n".join(f"- {b}" for b in session.blockers[:8]) if session.blockers else ""),
                  kind="notice", payload={"artefact": "repair_session"})

    def _repair_step(self, project: Project, session: RepairSession, step: str, detail: str, group: str = "") -> None:
        session.step = step  # type: ignore[assignment]
        session.detail = detail
        session.updated_at = time.time()
        session.log.append(RepairLogEntry(ts=session.updated_at, step=step, group=group, detail=detail[:400]))  # type: ignore[arg-type]
        session.log = session.log[-200:]
        project.put("repair_session", session)
        self._publish(project, {"type": "artefact", "artefact": "repair_session"})
        self._publish(project, {"type": "activity", "agent": "tester", "text": f"{STEP_TEXT.get(step, step)}: {detail}"[:200]})

    def _repair_stops(self) -> set[str]:
        stops: Any = getattr(self, "_repair_stop_requests", None)
        if stops is None:
            stops = set()
            self._repair_stop_requests = stops
        return stops
