"""Change Impact Studio: the ChangePlan lifecycle, mixed into the Orchestrator.

One flow for every kind of change:

    request -> analysis (agents only where needed, impact from the trace graph) -> developer approves the plan
    -> requirements/design written through the normal versioned paths -> targeted code proposal (only affected modules)
    -> developer approves the diff -> guarded write -> verification (tests in the sandbox + structural drift)

Principles: nothing consequential is written without an explicit approval; every approval re-checks the artefact
versions the plan was based on (optimistic locking -> `conflict`); a snapshot taken before the first write makes
every applied change restorable; a failure after a partial write says exactly what was written (`partial`).
"""

from __future__ import annotations

import re
import time

from .agents import Architect, DesignReviewer, RequirementsAnalyst
from .agents.developer import Developer
from .agents.tester import Tester
from .models.change import ChangePlan, ChangeStep, CodeChange, ImpactItem, Snapshot, Verification
from .models.code import CodeManifest, DriftReport, TestReport
from .models.verification import MutationReport
from .models.design import DesignModel
from .models.requirements import RequirementsDoc
from .models.review import ReviewReport
from .store import Project
from .store.project_store import _atomic_write
from .tools.failures import outcome_status
from .tools.preflight import local_roots
from .tools.change_intent import classify, deterministic_edit, mentioned_files, resolve_files
from .tools.change_scope import ORDER as CHANGE_ORDER, categorize, is_trivial, outcome as change_outcome, scope as change_scope
from .tools.codegen import module_map, package_name, sanitize_path
from .tools.codetrace import impact
from .tools.codewriter import CodeWriter, sha
from .tools.design_rules import check_design
from .tools.docs import describe_requirements_diff, design_diff, requirements_diff, unrequested_changes
from .tools.drift import compare_design_code, parse_sources
from .tools.locate import relevant_requirements
from .tools.pyast import requirement_markers
from .tools.ui_surface import route_files, ui_surface, user_visible

CHANGES_DIR = "maintenance/changes"
CONTINUATION = "design_approval"     # ChangePlan.source of the code update after a design approved in Architecture
OPEN_STATUSES = {"draft", "analyzing", "awaiting_approval", "awaiting_code_approval", "blocked", "conflict"}
MAX_REPAIR_ROUNDS = 2
DESIGN_KINDS = ("use-case", "class", "sequence", "component", "decision", "actor")


class ChangeError(Exception):
    """The requested change action is not possible in the plan's current state (reported as HTTP 409)."""


class ChangeBlocked(Exception):
    """A precondition of the analysis is missing. Retrying cannot help; the plan moves to "blocked" with a code the UI
    turns into the fitting next step (open a phase, pick a file, choose another kind)."""

    def __init__(self, code: str, message: str, candidates: list[str] | None = None):
        super().__init__(message)
        self.code = code
        self.candidates = candidates or []


# Messages of plans that failed on a missing precondition before "blocked" existed: read as blocked (history is kept).
LEGACY_BLOCKERS = {
    "There are no generated tests yet; generate them in P5 first.": "no_tests",
    "There is no generated code yet.": "no_code",
    "There is no generated code to fix yet.": "no_code",
    "There is no design yet; approve the requirements first.": "no_design",
    "There are no requirements yet; describe the idea in P1 first.": "no_requirements",
}


def blocker_of(plan: ChangePlan) -> str:
    """The missing precondition of a plan, also for plans recorded before the "blocked" status existed."""
    if plan.blocker:
        return plan.blocker
    if plan.status == "failed" and not plan.applied:
        return LEGACY_BLOCKERS.get(plan.error, "")
    return ""


def _is_open(plan: ChangePlan) -> bool:
    """Still waiting for the developer or for analysis, and nothing of it is applied yet."""
    return plan.status in OPEN_STATUSES or (plan.status == "failed" and not plan.applied)


def _type_of(ref: str) -> str:
    if re.fullmatch(r"REQ-\d+", ref):
        return "requirement"
    if re.fullmatch(r"UC-\d+", ref):
        return "use-case"
    if re.fullmatch(r"SEQ-\d+", ref):
        return "sequence"
    if re.fullmatch(r"DD-\d+", ref):
        return "decision"
    return ref.split(":", 1)[0] if ":" in ref else "element"


class ChangeMixin:
    # ------------------------------------------------------------------ storage

    def _plan_path(self, project: Project, change_id: str):
        if not re.fullmatch(r"CH-\d+", change_id):
            raise KeyError(change_id)
        return project.dir / CHANGES_DIR / f"{change_id}.json"

    def list_changes(self, project: Project) -> list[ChangePlan]:
        folder = project.dir / CHANGES_DIR
        plans = []
        for path in folder.glob("CH-*.json") if folder.exists() else []:
            try:
                plans.append(ChangePlan.model_validate_json(path.read_text(encoding="utf-8")))
            except ValueError:
                continue
        return sorted(plans, key=lambda p: int(p.id.split("-")[1]), reverse=True)

    def get_change(self, project: Project, change_id: str) -> ChangePlan:
        path = self._plan_path(project, change_id)
        if not path.exists():
            raise KeyError(change_id)
        return ChangePlan.model_validate_json(path.read_text(encoding="utf-8"))

    def _save_plan(self, project: Project, plan: ChangePlan) -> None:
        plan.updated_at = time.time()
        _atomic_write(self._plan_path(project, plan.id), plan.model_dump_json(indent=1))
        self._publish(project, {"type": "artefact", "artefact": "change", "change_id": plan.id, "status": plan.status})

    def _step(self, plan: ChangePlan, actor: str, action: str, detail: str = "", status: str = "ok") -> None:
        plan.steps.append(ChangeStep(ts=time.time(), actor=actor, action=action, detail=detail[:2000], status=status))  # type: ignore[arg-type]

    def _move(self, project: Project, plan: ChangePlan, status: str, actor: str, action: str, detail: str = "",
              step_status: str = "ok") -> None:
        if not plan.can_move_to(status):
            raise ChangeError(f"{plan.id} is {plan.status.replace('_', ' ')}; it cannot move to {status.replace('_', ' ')}.")
        plan.status = status  # type: ignore[assignment]
        self._step(plan, actor, action, detail, step_status)
        self._save_plan(project, plan)

    def _account(self, project: Project, plan: ChangePlan) -> None:
        """Add the AI calls of the current operation to the plan (only the part not added yet)."""
        op = self._ops.get(project.id)
        if op is None:
            return
        done_calls, done_cached = self._accounted.get(op.op_id, (0, 0))
        plan.llm_calls += op.calls - done_calls
        plan.llm_cached += op.cached - done_cached
        self._accounted[op.op_id] = (op.calls, op.cached)

    # ------------------------------------------------------------------ entry points (called by the API)

    def create_change(self, project_id: str, kind: str, text: str, source: str = "studio", file: str = "") -> ChangePlan:
        from .orchestrator import BusyError
        if self.is_busy(project_id):
            raise BusyError("The agents are still working; try again in a moment.")
        project = self.store.get(project_id)
        intent = classify(text)
        plan = self._new_plan(project, intent.kind if kind == "auto" else kind, text, source)
        plan.intent_reason = intent_note(intent, plan.kind)
        plan.file_hint = file
        self._save_plan(project, plan)
        self._launch(project_id, f"analysing change {plan.id}", lambda p: self._analyze_change(p, plan.id),
                     phase="maintenance" if project.meta().phases["maintenance"].status != "locked" else "")
        return plan

    def suggest_change(self, project_id: str, text: str) -> dict:
        """The workflow Wingman would pick for a request, and the files it names (deterministic, no AI)."""
        project = self.store.get(project_id)
        intent = classify(text)
        files = CodeWriter(project).list_files() if self._manifest(project) is not None else []
        match = resolve_files(intent.files, files) if intent.files and files else None
        return {**intent.as_dict(), "code_exists": bool(files),
                "resolved": match.resolved if match else [],
                "missing": match.missing if match else ([] if files else intent.files),
                "ambiguous": match.ambiguous if match else {}, "similar": match.similar if match else []}

    def retarget_change(self, project_id: str, change_id: str, kind: str, file: str = "") -> None:
        """Analyse a stopped plan again as another kind, or with a file the developer picked. History is kept."""
        from .orchestrator import BusyError
        if self.is_busy(project_id):
            raise BusyError("The agents are still working; try again in a moment.")
        project = self.store.get(project_id)
        plan = self.get_change(project, change_id)
        if kind not in ("requirement", "design", "code", "bug", "tests", "edit"):
            raise ChangeError(f"Unknown change kind '{kind}'.")
        if not plan.can_move_to("analyzing"):
            raise ChangeError(f"{plan.id} cannot be analysed again while it is {plan.status.replace('_', ' ')}.")
        if file and file not in CodeWriter(project).list_files():
            raise ChangeError(f"{file} is not a file of the generated application.")
        before = plan.kind
        plan.kind, plan.file_hint = kind, file or plan.file_hint  # type: ignore[assignment]
        plan.blocker, plan.candidates = "", []
        self._step(plan, "developer", "Changed the kind of change" if kind != before else "Picked the file to edit",
                   (f"{before} → {kind}" if kind != before else "") + (f"; file {file}" if file else ""), "info")
        self._save_plan(project, plan)
        self._launch(project_id, f"re-analysing change {plan.id}", lambda p: self._analyze_change(p, change_id))

    def _new_plan(self, project: Project, kind: str, text: str, source: str) -> ChangePlan:
        if kind not in ("requirement", "design", "code", "bug", "tests", "edit"):
            raise ChangeError(f"Unknown change kind '{kind}'.")
        existing = self.list_changes(project)
        number = max((int(p.id.split("-")[1]) for p in existing), default=0) + 1
        now = time.time()
        plan = ChangePlan(id=f"CH-{number}", project_id=project.id, kind=kind, request=text.strip(),  # type: ignore[arg-type]
                          created_at=now, updated_at=now, source=source)
        self._step(plan, "developer", {"requirement": "Requested a requirement change", "design": "Requested a design change",
                                       "code": "Asked to reconcile code and design", "bug": "Reported a bug",
                                       "tests": "Asked to close verification gaps", "edit": "Asked for a code edit"}[kind], text[:500])
        self._save_plan(project, plan)
        return plan

    def reanalyze_change(self, project_id: str, change_id: str, fresh: bool = False) -> None:
        project = self.store.get(project_id)
        plan = self.get_change(project, change_id)
        if not plan.can_move_to("analyzing"):
            raise ChangeError(f"{plan.id} cannot be analysed again while it is {plan.status.replace('_', ' ')}.")
        self._launch(project_id, f"re-analysing change {plan.id}", lambda p: self._analyze_change(p, change_id), fresh=fresh)

    def approve_change(self, project_id: str, change_id: str, resolution: str | None = None) -> None:
        project = self.store.get(project_id)
        plan = self.get_change(project, change_id)
        if plan.status != "awaiting_approval":
            raise ChangeError(f"{plan.id} is not waiting for approval (it is {plan.status.replace('_', ' ')}).")
        if plan.kind == "code" and resolution not in plan.resolution_options:
            raise ChangeError("Choose how to resolve the differences: " + ", ".join(plan.resolution_options))
        if plan.source == CONTINUATION and resolution not in plan.resolution_options:
            raise ChangeError("Choose: " + ", ".join(plan.resolution_options))
        self._launch(project_id, f"applying change {plan.id}", lambda p: self._apply_change(p, change_id, resolution))

    def approve_change_code(self, project_id: str, change_id: str) -> None:
        project = self.store.get(project_id)
        plan = self.get_change(project, change_id)
        if plan.status != "awaiting_code_approval":
            raise ChangeError(f"{plan.id} has no code change waiting for approval.")
        self._launch(project_id, f"applying the code of {plan.id}", lambda p: self._apply_change_code(p, change_id))

    def reject_change(self, project_id: str, change_id: str, keep_applied: bool = False) -> ChangePlan:
        """Decline the pending gate. At the code gate of a requirement/design change, the first gate already wrote new
        approved requirement/design versions. Rejecting the code then RESTORES them by default (no mixed state: a design
        the code does not implement); `keep_applied` keeps them deliberately, and the code is marked stale."""
        from .orchestrator import BusyError
        if self.is_busy(project_id):
            raise BusyError("The agents are still working; try again in a moment.")
        project = self.store.get(project_id)
        plan = self.get_change(project, change_id)
        if plan.status not in ("draft", "awaiting_approval", "awaiting_code_approval", "blocked", "failed") or \
                (plan.status == "failed" and plan.applied):
            raise ChangeError(f"{plan.id} cannot be rejected while it is {plan.status.replace('_', ' ')}.")
        if plan.status in ("blocked", "failed"):
            self._move(project, plan, "rejected", "developer", "Dismissed the request", "Nothing was applied.", "info")
            self._record_change(project, "change_rejected", f"{plan.id} dismissed: {plan.request[:150]}")
            return plan
        if plan.status == "awaiting_code_approval" and plan.verification is not None and plan.repair_rounds:
            # A repair diff: the change itself is applied and its verification failed. Rejecting the repair keeps that
            # state as it is (nothing is restored); the plan's record of the written code is the one before the repair.
            plan.code_changes = list(plan.written_changes) or plan.code_changes
            self._move(project, plan, "verification_failed", "developer", "Rejected the repair diff",
                       "The repair was not written. The change stays applied with its failed verification; repair it "
                       "again, or restore the change.", "info")
            self._record_change(project, "change_rejected", f"{plan.id} repair diff rejected")
            return plan
        partial = plan.status == "awaiting_code_approval" and bool(plan.applied)
        if plan.source == CONTINUATION:
            self._move(project, plan, "rejected", "developer", "Rejected the code update",
                       f"Nothing was written. Design v{plan.design_to} stays approved; the code stays marked out of date "
                       "(built from design v" + str(plan.design_from) + "). Create the update again from the Code page, "
                       "or restore an older design in Architecture.", "info")
            self._record_change(project, "change_rejected", f"{plan.id} code update for design v{plan.design_to} rejected")
            return plan
        if not partial:
            self._move(project, plan, "rejected", "developer", "Rejected the proposal", "Nothing was applied.", "info")
            self._record_change(project, "change_rejected", f"{plan.id} rejected: {plan.request[:150]}")
            return plan
        if keep_applied:
            self._move(project, plan, "rejected", "developer", "Rejected the code diff, kept the rest",
                       f"Kept: {', '.join(plan.applied)}. The code was not changed, so it does not implement them yet; "
                       "the code is marked stale. Restore the change to undo them.", "warning")
            self._mark_stale(project, ["code"], f"{plan.id}: the code diff was rejected; the code does not implement "
                             f"{', '.join(plan.applied)} yet")
            self._record_change(project, "change_rejected", f"{plan.id} code rejected, {', '.join(plan.applied)} kept")
            return plan
        self._move(project, plan, "rejected", "developer", "Rejected the code diff",
                   f"Restoring what the approved plan wrote ({', '.join(plan.applied)}), so requirements, design and code "
                   "stay consistent.", "info")
        self._record_change(project, "change_rejected", f"{plan.id} rejected: {plan.request[:150]}")
        self._launch(project_id, f"restoring the state before {plan.id}", lambda p: self._restore_change(p, change_id))
        return plan

    def change_extras(self, project: Project, plan: ChangePlan) -> dict:
        """Read model for the Change Studio: scope buckets, edit categories, approval gates and an honest outcome."""
        manifest = self._manifest(project)
        deploy = {f.path for f in manifest.files if f.kind == "deploy"} if manifest else set()
        snap = plan.snapshot.files if plan.snapshot else {}
        categories = []
        for c in plan.code_changes:
            if c.category:
                cat = {"category": c.category, "summary": c.summary, "flags": c.flags}
            elif c.path in snap or c.new_file:      # plans recorded before categories: compare with the snapshot
                cat = categorize(c.path, snap.get(c.path), c.content)
            else:
                cat = {"category": "", "summary": "", "flags": []}
            categories.append({"path": c.path, **cat})
        valid_now = None
        if plan.verification is not None and plan.status == "completed":
            report = project.read("testrun", TestReport)
            if report is not None and report.code_version >= plan.verification.code_version:
                valid_now = self._currency(project, report).valid
        trivial = plan.kind == "edit" and is_trivial([c for c in categories if c["category"]])
        return {
            "scope": change_scope(plan, deploy),
            "categories": categories,
            "trivial": trivial,
            "show_blueprint": bool(plan.impact) and not trivial and plan.kind != "edit",
            "outcome": change_outcome(plan, valid_now),
            "gates": _gates(plan),
        }

    def restore_change(self, project_id: str, change_id: str) -> None:
        project = self.store.get(project_id)
        plan = self.get_change(project, change_id)
        if plan.snapshot is None or not plan.applied:
            raise ChangeError(f"{plan.id} has not written anything, so there is nothing to restore.")
        if not plan.can_move_to("restored") and plan.status not in ("rejected",):
            raise ChangeError(f"{plan.id} cannot be restored while it is {plan.status.replace('_', ' ')}.")
        newer = self._changed_since_applied(project, plan) + self._artefacts_changed_since(project, plan)
        if newer:
            raise ChangeError(f"{', '.join(newer)} changed after {plan.id} was applied. Restoring would overwrite that newer "
                              "work, so nothing was restored. Restore or undo the later change first, or edit the file by hand.")
        self._launch(project_id, f"restoring the state before {plan.id}", lambda p: self._restore_change(p, change_id))

    @staticmethod
    def _written_versions(plan: ChangePlan) -> dict[str, int]:
        """artefact -> the version this plan wrote ("requirements v4", "design v7" in plan.applied)."""
        out: dict[str, int] = {}
        for entry in plan.applied:
            m = re.match(r"(requirements|design) v(\d+)", entry)
            if m:
                out[m.group(1)] = max(out.get(m.group(1), 0), int(m.group(2)))
        return out

    def _artefacts_changed_since(self, project: Project, plan: ChangePlan) -> list[str]:
        """Requirements/design this plan wrote that have newer versions now (a restore would undo that later work)."""
        meta = project.meta()
        return [f"{name} (v{v} → v{meta.versions.get(name, 0)})" for name, v in self._written_versions(plan).items()
                if meta.versions.get(name, 0) > v]

    def _changed_since_applied(self, project: Project, plan: ChangePlan) -> list[str]:
        """Files this plan wrote whose content is now neither what it wrote nor what was there before (newer work)."""
        writer = CodeWriter(project)
        before = plan.snapshot.files if plan.snapshot else {}
        changed = []
        for change in plan.written_changes or plan.code_changes:
            try:
                now = writer.read(change.path)
            except Exception:
                continue
            if now not in (change.content, before.get(change.path)):
                changed.append(change.path)
        return changed

    def _rebase_equivalent_design(self, project: Project) -> bool:
        """The code was built from design vA; the approved design is vB with the same content (a restore writes old
        content under a new number). Record vB as the code's design, so no false code update appears. History stays."""
        manifest = self._manifest(project)
        meta = project.meta()
        approved = meta.approved_versions.get("design", 0)
        if manifest is None or not approved or not manifest.design_version or manifest.design_version == approved:
            return False
        old = project.version("design", manifest.design_version, DesignModel)
        new = project.version("design", approved, DesignModel)
        if old is None or new is None or any(design_diff(old, new).values()):
            return False
        approved_r = meta.approved_versions.get("requirements", 0)
        if manifest.requirements_version and approved_r and manifest.requirements_version != approved_r and                 self._requirements_differ(project, manifest.requirements_version, approved_r):
            return False
        manifest.design_version = approved
        if approved_r:
            manifest.requirements_version = approved_r
        project.amend("code", manifest)
        return True

    def repair_change(self, project_id: str, change_id: str) -> None:
        project = self.store.get(project_id)
        plan = self.get_change(project, change_id)
        if plan.status != "verification_failed":
            raise ChangeError("Only a change whose verification failed can be repaired.")
        if plan.repair_rounds >= MAX_REPAIR_ROUNDS:
            raise ChangeError(f"The repair limit ({MAX_REPAIR_ROUNDS} rounds) is reached. Look at the failures yourself, "
                              "or restore the change.")
        self._launch(project_id, f"diagnosing the failures of {plan.id}", lambda p: self._repair_change(p, change_id))

    # ------------------------------------------------------------------ design approved outside the Change Studio

    def open_continuation(self, project: Project) -> ChangePlan | None:
        """The open plan that carries the code to the approved design, if any (at most one is ever open)."""
        return next((p for p in self.list_changes(project) if p.source == CONTINUATION and _is_open(p)), None)

    def pending_code_update(self, project: Project) -> dict | None:
        """The tracked change every page points to when the code has to follow the design (None: nothing pending)."""
        plans = self.list_changes(project)
        plan = next((p for p in plans if p.source == CONTINUATION and _is_open(p)), None) or next(
            (p for p in plans if p.kind in ("design", "requirement") and p.status == "awaiting_code_approval"), None)
        if plan is None:
            return None
        return {"id": plan.id, "status": plan.status, "source": plan.source, "design_from": plan.design_from,
                "design_to": plan.design_to, "code_files": len(plan.code_changes),
                "files": [f for f in plan.affected_files if f.endswith(".py") and not f.startswith("tests/")]}

    def alignment_of(self, project: Project) -> dict:
        """One answer for every page: is the code built from the approved design, is a tracked update pending, and is
        the stored drift result for the CURRENT design and code (never an old 'in sync')."""
        meta = project.meta()
        manifest = self._manifest(project)
        design_v = meta.versions.get("design", 0)
        approved = meta.approved_versions.get("design", 0)
        code_v = meta.versions.get("code", 0)
        if manifest is None:
            return {"code_state": "none", "design_version": design_v, "approved_design_version": approved,
                    "code_version": 0, "code_design_version": 0, "pending_change": None, "drift": None, "smoke": None,
                    "deployment": None}
        pending = self.pending_code_update(project)
        behind = bool(approved) and manifest.design_version != approved
        # The design was taken from the code and waits for approval: the code is not behind, the design is ahead.
        from_code = behind and manifest.design_version == design_v and design_v > approved
        drift = project.read("drift", DriftReport)
        current = drift is not None and drift.design_version == design_v and drift.code_version == code_v
        structural = len([i for i in drift.items if i.severity != "info" and i.kind != "file_edited"]) if current else None
        if not behind:
            state = "current"
        elif from_code:
            state = "design_from_code"
        elif pending is not None and pending["status"] == "awaiting_code_approval":
            state = "awaiting_code_approval"
        elif pending is not None:
            state = "update_pending"
        else:
            state = "update_required"
        return {
            "code_state": state,
            "design_version": design_v, "approved_design_version": approved, "design_in_review": design_v != approved,
            "code_version": code_v, "code_design_version": manifest.design_version,
            "pending_change": pending,
            "drift": {"current": current, "structural": structural,
                      "edited_files": len(drift.edited_files) if current and drift else None,
                      "scanned_design_version": drift.design_version if drift else 0,
                      "scanned_code_version": drift.code_version if drift else 0},
            "smoke": manifest.smoke.model_dump() if manifest.smoke else None,
            "deployment": self._deployment_state(project),
        }

    def _deployment_state(self, project: Project) -> dict | None:
        """Approval of the deployment configuration and verified deployment, kept apart (see deploy_status)."""
        status = self.deploy_status(project)
        if status["stage"] == "none":
            return None
        return {"stage": status["stage"], "label": status["label"], "verified": status["verified"],
                "approved": status["approved"], "current": status["current"]}

    def continue_design(self, project_id: str) -> None:
        """Create (or reuse) the code update for the approved design on request (Code page), deterministic."""
        project = self.store.get(project_id)
        manifest = self._manifest(project)
        meta = project.meta()
        if manifest is None:
            raise ChangeError("There is no generated code yet; generate it in P4.")
        if meta.phases["design"].status != "approved":
            raise ChangeError("The design is not approved; approve it in Architecture first.")
        if manifest.design_version == meta.approved_versions.get("design", 0):
            raise ChangeError(f"The code was built from the approved design v{manifest.design_version}; nothing to update.")
        self._launch(project_id, "preparing the code update", self._continue_design, phase="maintenance"
                     if meta.phases["maintenance"].status != "locked" else "")

    async def _continue_after_design_approval(self, project: Project, manifest: CodeManifest, version: int) -> None:
        """Design `version` was just approved and code exists. Code built from an older design gets ONE tracked
        continuation (no AI call, nothing written); an identical design keeps the code current."""
        if manifest.design_version == version:
            self._say(project, "system", f"Design v{version} approved. The code was built from it, so it is still current.",
                      kind="approval")
            return
        old = project.version("design", manifest.design_version, DesignModel) if manifest.design_version else None
        new = project.read("design", DesignModel)
        built_from = manifest.design_version
        approved_r = project.meta().approved_versions.get("requirements", 0)
        requirements_moved = bool(manifest.requirements_version) and bool(approved_r) and \
            manifest.requirements_version != approved_r and self._requirements_differ(project, manifest.requirements_version,
                                                                                      approved_r)
        if old is not None and new is not None and not any(design_diff(old, new).values()) and not requirements_moved:
            # Same content under a new number: the code still implements it. Record that, without a new code version.
            manifest.design_version = version
            project.amend("code", manifest)
            meta = project.meta()
            if meta.phases["code"].status == "stale" and meta.approved_versions.get("code") == meta.versions.get("code"):
                self._phase(project, "code", "approved", f"Design v{version} has the same content; the code is current")
            self._scan_drift(project, quiet=True)
            self._close_continuations(project, f"design v{version} has the same content as the code's design")
            self._say(project, "system", f"Design v{version} approved. It has the same content as design "
                      f"v{built_from} the code was built from, so the code is still current.",
                      kind="approval")
            return
        plan = await self._continue_design(project)
        if plan is None:
            return
        files = [f for f in plan.affected_files if f.endswith(".py") and not f.startswith("tests/")]
        self._phase(project, "code", "stale", f"Built from design v{built_from}; {plan.id} updates it to design v{version}")
        self._say(project, "system",
                  f"Design v{version} approved. The code was built from design v{built_from}. **{plan.id}** in Changes "
                  + (f"lists {len(files)} source file{'s' if len(files) != 1 else ''} that may need an update "
                     f"({', '.join(files[:4])}{'…' if len(files) > 4 else ''})" if files
                     else "lists the changed design elements (no source module maps to them directly)")
                  + ". Open it to request a focused code proposal (one AI call); no file is written until you approve "
                  "the diff. Full regeneration is not needed.",
                  kind="approval", payload={"change_id": plan.id, "continuation": True})

    def _requirements_differ(self, project: Project, a: int, b: int) -> bool:
        old_r = project.version("requirements", a, RequirementsDoc)
        new_r = project.version("requirements", b, RequirementsDoc)
        return old_r is not None and new_r is not None and any(requirements_diff(old_r, new_r).values())

    async def _continue_design(self, project: Project) -> ChangePlan | None:
        manifest = self._manifest(project)
        meta = project.meta()
        approved = meta.approved_versions.get("design", 0)
        if manifest is None or not approved or manifest.design_version == approved:
            return None
        plan = self.open_continuation(project)
        if plan is not None and plan.design_to == approved and plan.design_from == manifest.design_version and \
                plan.base_versions.get("code") == meta.versions.get("code", 0) and \
                plan.status in ("analyzing", "awaiting_approval", "awaiting_code_approval"):
            return plan          # the same transition again (refresh, repeated approval): no second plan, no new analysis
        request = self._continuation_request(project, manifest.design_version, approved)
        if plan is None:
            plan = self._new_plan(project, "design", request, CONTINUATION)
            plan.steps[-1].action = f"Approved design v{approved} in Architecture"
            plan.steps[-1].detail = f"The code was built from design v{manifest.design_version}."
        else:
            if plan.code_changes:
                self._step(plan, "system", "Discarded the proposed diff",
                           f"It was made for design v{plan.design_to} and code v{plan.code_base_version}; the approved "
                           f"design is now v{approved} (code v{meta.versions.get('code', 0)}). A diff is never moved to "
                           "another version: the plan is analysed again.", "warning")
            else:
                self._step(plan, "system", f"Design v{approved} approved", "The plan is analysed again for it.", "info")
            plan.request, plan.code_changes, plan.resolution = request, [], ""
        self._save_plan(project, plan)
        await self._analyze_change(project, plan.id)
        self._supersede_competing(project, plan.id)
        return self.get_change(project, plan.id)

    def _supersede_competing(self, project: Project, current_id: str) -> None:
        """Plans that would update the code from an older design than the one now approved can never apply (their diff
        or base is stale). They are marked "conflict" with the reason and the plan that is actionable now; nothing of
        them is discarded or rebased, and the version checks at their gates stay in force."""
        design_now = project.meta().versions.get("design", 0)
        for other in self.list_changes(project):
            if other.id == current_id or other.source == CONTINUATION:
                continue
            stale = (other.status == "awaiting_code_approval" and other.code_design_version
                     and other.code_design_version != design_now) or \
                    (other.status == "awaiting_approval" and other.kind in ("design", "requirement")
                     and other.base_versions.get("design", design_now) != design_now)
            if stale and other.can_move_to("conflict"):
                other.error = (f"Design v{design_now} was approved in Architecture after this plan was made, so its "
                               f"{'code diff' if other.status == 'awaiting_code_approval' else 'proposal'} is out of date and "
                               f"cannot be applied. The current code update is {current_id}; analyse this plan again only if "
                               "it is still needed.")
                self._move(project, other, "conflict", "system", f"Superseded by {current_id}", other.error, "warning")

    def _continuation_request(self, project: Project, built_from: int, approved: int) -> str:
        notes = [h.get("summary", "") for h in project.history()
                 if h.get("artefact") == "design" and built_from < int(h.get("version", 0)) <= approved and h.get("summary")]
        return (f"Update the code to the approved design v{approved} (approved in Architecture; the code was built from "
                f"design v{built_from}). Change only what the design revision requires."
                + ("\nDesign revisions since then:\n" + "\n".join(f"- {n}" for n in notes[-4:]) if notes else ""))

    def _analyze_continuation(self, project: Project, plan: ChangePlan) -> None:
        """Deterministic: what the approved design changed compared with the design the code was built from."""
        manifest = self._manifest(project)
        if manifest is None:
            raise ChangeBlocked("no_code", "There is no generated code yet.")
        meta = project.meta()
        plan.design_from = manifest.design_version
        plan.design_to = meta.approved_versions.get("design", 0)
        if meta.versions.get("design", 0) != plan.design_to:
            raise ChangeBlocked("no_design", f"Design v{meta.versions.get('design', 0)} is not approved yet; approve it "
                                "in Architecture first (the code follows the approved design only).")
        old = project.version("design", plan.design_from, DesignModel) if plan.design_from else None
        new = project.read("design", DesignModel)
        plan.proposed_design = None                    # the approved design is authoritative; nothing is proposed again
        plan.design_diff = design_diff(old, new)
        changed_classes = sorted({r.removeprefix("class:") for r in _design_refs(plan.design_diff) if r.startswith("class:")})
        self._step(plan, "tool:design-diff", f"Compared design v{plan.design_to} with design v{plan.design_from}",
                   _diff_line(plan.design_diff) or "no element differs", "info")
        # Requirements the code does not implement yet: from the requirements version the code was built from (the
        # manifest's baseline moves only when code implements a design) to the approved version, across any number of
        # intermediate revisions. Added functional requirements become test obligations, exactly as in a Change Studio
        # requirement change (_plan_impact -> tests_to_write -> written at the code gate).
        base_r = manifest.requirements_version
        approved_r = meta.approved_versions.get("requirements", 0)
        plan.requirements_diff = {}
        if base_r and approved_r and base_r != approved_r:
            old_r = project.version("requirements", base_r, RequirementsDoc)
            new_r = project.version("requirements", approved_r, RequirementsDoc)
            if old_r is not None and new_r is not None:
                plan.requirements_diff = requirements_diff(old_r, new_r)
                self._step(plan, "tool:requirements-diff",
                           f"Compared requirements v{approved_r} with v{base_r} (the code's baseline)",
                           _diff_line(plan.requirements_diff) or "no requirement differs", "info")
                changed_ids = plan.requirements_diff.get("changed", [])
                if changed_ids:
                    plan.risks.append("Changed requirements (" + ", ".join(changed_ids) + "): their existing tests run after "
                                      "the update and may assert the old wording; new acceptance criteria are listed under "
                                      "Criterion coverage in P5.")
                if plan.requirements_diff.get("removed"):
                    plan.risks.append("Removed requirements (" + ", ".join(plan.requirements_diff["removed"]) + "): tests "
                                      "linked to them are kept; remove them deliberately if they no longer apply.")
        seeds = (plan.design_diff.get("changed", []) + plan.design_diff.get("removed", [])
                 + plan.requirements_diff.get("changed", []) + plan.requirements_diff.get("removed", []))
        self._plan_impact(project, plan, seeds, _design_refs(plan.design_diff))
        # Removed classes live in the module of the OLD design; structural drift adds what the AST comparison sees.
        if old is not None:
            old_map = module_map(old)
            known = {f.path for f in manifest.files}
            gone = [old_map[c] for c in (r.removeprefix("class:") for r in plan.design_diff.get("removed", [])
                                         if r.startswith("class:")) if c in old_map and old_map[c] in known]
            plan.affected_files = sorted({*plan.affected_files, *gone})
        drift = self._scan_drift(project, quiet=True)
        structural = [i for i in (drift.items if drift else []) if i.severity != "info" and i.kind != "file_edited"]
        plan.findings = [i.model_dump() for i in structural]
        drift_classes = {i.element.split(".")[0].removeprefix("class:") for i in structural}
        plan.affected_classes = sorted({*plan.affected_classes, *changed_classes, *(c for c in drift_classes if c)})
        plan.affected_files = sorted({*plan.affected_files, *(i.path for i in structural if i.path)})
        sources = [f for f in plan.affected_files if f.endswith(".py") and not f.startswith("tests/")]
        plan.understanding = (f"Design v{plan.design_to} is approved, but the code was built from design v{plan.design_from}. "
                              f"{len(changed_classes)} class(es) changed in the design"
                              + (f" ({', '.join(changed_classes[:6])})" if changed_classes else "")
                              + f"; {len(structural)} structural difference(s) between the code and the approved design"
                              + (f"; {len(sources)} source file(s) may need an update." if sources else
                                 "; no source module maps to the changed elements.")
                              + " Behaviour described in the design (method descriptions, decisions) is compared by "
                              "version, not by the syntax tree: the Developer reads the revision.")
        self._step(plan, "tool:drift", "Compared the code with the approved design (AST)",
                   f"{len(structural)} structural difference(s)", "warning" if structural else "ok")
        plan.resolution_options = ["propose_code", "keep_code"] if sources else ["keep_code", "propose_code"]
        plan.risks.append("Requesting the code proposal makes one Developer call (plus up to two tool steps). Nothing is "
                          "written before you approve the diff.")
        if not sources:
            plan.risks.append("No source module maps to the changed design elements. If the code already does what the "
                              "design says, keep it as it is; the structure check runs before that is accepted.")
        if plan.tests_to_write:
            plan.risks.append("New requirements without tests: " + ", ".join(plan.tests_to_write) + ". With the code diff "
                              "(or when keeping the code) the Tester writes tests for only these requirements (one AI call) "
                              "as a new test file; existing tests are not changed.")

    def _close_continuations(self, project: Project, reason: str, require_structure: bool = False) -> None:
        """Open continuations the code has caught up with (regenerated, updated by another change, reconciled directly)
        are superseded; their record stays. With `require_structure`, only when the AST comparison finds no remaining
        difference; otherwise the plan stays open with a note (partly resolved)."""
        manifest = self._manifest(project)
        if manifest is None:
            return
        remaining = 0
        if require_structure:
            drift = project.read("drift", DriftReport)
            remaining = len([i for i in (drift.items if drift else []) if i.severity != "info" and i.kind != "file_edited"])
        for plan in self.list_changes(project):
            if plan.source != CONTINUATION or not _is_open(plan) or plan.status in ("analyzing", "draft"):
                continue
            if remaining and plan.design_to and manifest.design_version < plan.design_to:
                self._step(plan, "system", "Partly resolved elsewhere",
                           f"{reason}; {remaining} structural difference(s) remain, so this update stays open.", "warning")
                self._save_plan(project, plan)
                continue
            if plan.design_to and manifest.design_version >= plan.design_to and plan.can_move_to("rejected"):
                self._move(project, plan, "rejected", "system", "Superseded", reason + ". Nothing of this plan was applied.",
                           "info")
            elif plan.status in ("blocked", "conflict", "failed") and plan.design_to and manifest.design_version >= plan.design_to:
                plan.status = "rejected"  # type: ignore[assignment]
                self._step(plan, "system", "Superseded", reason, "info")
                self._save_plan(project, plan)

    async def _keep_code(self, project: Project, plan: ChangePlan) -> None:
        """The developer confirms the existing code already implements the approved design (no file changes). Accepted
        only when the structure matches; the code manifest records the design it now corresponds to."""
        drift = self._scan_drift(project, quiet=True)
        structural = [i for i in (drift.items if drift else []) if i.severity != "info" and i.kind != "file_edited"]
        if structural:
            plan.error = (f"{len(structural)} structural difference(s) remain between the code and design v{plan.design_to} "
                          "(" + "; ".join(i.detail for i in structural[:3]) + "). The code cannot be kept as it is; request "
                          "a code proposal instead.")
            self._move(project, plan, "failed", "tool:drift", "Code does not match the approved design", plan.error, "failed")
            return
        manifest = self._manifest(project)
        version = self._save_manifest(project, manifest, "maintainer",
                                      f"{plan.id}: confirmed for design v{plan.design_to} (no file changed)",
                                      implements_design=True)
        meta = project.meta()
        meta.basis["code"] = meta.versions.get("design", 0)
        was_approved = bool(meta.approved_versions.get("code"))
        if was_approved:
            meta.approved_versions["code"] = version
        project.save_meta(meta)
        plan.applied.append(f"code v{version} (confirmed for design v{plan.design_to}; no file changed)")
        if was_approved:
            self._phase(project, "code", "approved", f"Confirmed for design v{plan.design_to} by {plan.id}")
        if plan.tests_to_write and any(f.kind == "test" for f in manifest.files):
            # New requirements still need tests of their own, also when the code already fits (same mechanism as the
            # code gate of a requirement change); then the tests run as for every applied change.
            self._save_plan(project, plan)
            await self._write_change_tests(project, plan)
            await self._verify_change(project, plan)
            return
        report = project.read("testrun", TestReport)
        if report is not None and report.ok and self._currency(project, report).valid and \
                project.meta().phases["tests"].status == "stale":
            self._phase(project, "tests", "approved", "No file changed; the last run still applies")
        self._scan_drift(project, quiet=True)
        self._finish(project, plan, "completed", "Kept the code",
                     f"The developer confirmed that the code implements design v{plan.design_to}; no file was changed and "
                     "the structure matches. Behaviour is evidenced only by the existing tests.")

    # ------------------------------------------------------------------ analysis

    async def _analyze_change(self, project: Project, change_id: str) -> None:
        plan = self.get_change(project, change_id)
        self._move(project, plan, "analyzing", "system", "Analysis started")
        meta = project.meta()
        plan.base_versions = {k: meta.versions.get(k, 0) for k in ("requirements", "design", "code")}
        plan.error, plan.risks, plan.findings, plan.code_changes = "", [], [], []
        plan.blocker, plan.candidates = "", []
        plan.user_visible, plan.ui_files = False, []
        try:
            if plan.kind == "edit":
                await self._analyze_edit(project, plan)
            elif plan.kind == "requirement":
                await self._analyze_requirement(project, plan)
            elif plan.kind == "design" and plan.source == CONTINUATION:
                self._analyze_continuation(project, plan)
            elif plan.kind == "design":
                await self._analyze_design(project, plan)
            elif plan.kind == "code":
                self._analyze_code(project, plan)
            elif plan.kind == "tests":
                await self._analyze_tests(project, plan)
            else:
                await self._analyze_bug(project, plan)
        except ChangeBlocked as e:
            # A missing precondition is not a failure of the agents: say what is missing; retrying would not help.
            plan.error, plan.blocker, plan.candidates = str(e), e.code, e.candidates
            self._account(project, plan)
            self._move(project, plan, "blocked", "system", "Cannot continue yet", plan.error, "warning")
            return
        except Exception as e:
            plan.error = str(e)[:500] or e.__class__.__name__
            self._account(project, plan)
            self._move(project, plan, "failed", "system", "Analysis failed", plan.error, "failed")
            raise
        self._account(project, plan)
        target = "awaiting_code_approval" if plan.code_changes else "awaiting_approval"
        self._move(project, plan, target, "system", "Plan ready for your review",
                   "Nothing has been applied yet." if target == "awaiting_approval" else "Code diff ready; nothing written yet.")
        if plan.source != CONTINUATION:   # the approval that created a continuation says it in its own words
            self._say(project, "system", f"**{plan.id}** is ready for review in the Change Studio. Nothing has been applied yet.",
                      kind="notice", payload={"change_id": plan.id})

    async def _analyze_requirement(self, project: Project, plan: ChangePlan) -> None:
        from .orchestrator import _unique_ids
        doc = project.read("requirements", RequirementsDoc)
        if doc is None:
            raise ChangeBlocked("no_requirements", "There are no requirements yet; describe the idea in P1 first.")
        next_id = self.next_requirement_number(project)
        revision = await RequirementsAnalyst(self._context(project)).revise(doc, plan.request, next_id)
        new_doc = _unique_ids(revision.document, start=next_id)
        plan.proposed_requirements = new_doc
        plan.requirements_diff = requirements_diff(doc, new_doc)
        plan.understanding = revision.change_summary
        changed = plan.requirements_diff
        self._step(plan, "analyst", "Proposed requirement changes", _diff_line(changed) or "no requirement changes")
        if not any(changed.values()):
            plan.risks.append("The Analyst proposed no change to the requirements. Re-phrase the request, or reject it.")
            self._plan_impact(project, plan, [], set())
            return
        design = project.read("design", DesignModel)
        if design is not None:
            description = describe_requirements_diff(changed, doc, new_doc)
            revision_d = await Architect(self._context(project)).revise(design, new_doc, (
                "The requirements are about to change as follows:\n" + description
                + "\nUpdate the design so it realizes the new requirements. Change only what these changes need."))
            self._set_design_proposal(project, plan, design, revision_d.design, new_doc,
                                      plan.request + "\n" + description, revision_d.change_summary)
        # Seeds: changed/removed requirements plus the existing design elements the proposal edits, so an added
        # requirement still shows the code and tests that sit behind the classes it touches.
        seeds = changed["changed"] + changed["removed"] + plan.design_diff.get("changed", []) + plan.design_diff.get("removed", [])
        self._plan_impact(project, plan, seeds, _design_refs(plan.design_diff))

    async def _analyze_design(self, project: Project, plan: ChangePlan) -> None:
        design = project.read("design", DesignModel)
        requirements = project.read("requirements", RequirementsDoc)
        if design is None or requirements is None:
            raise ChangeBlocked("no_design", "There is no design yet; approve the requirements first.")
        revision = await Architect(self._context(project)).revise(design, requirements, plan.request)
        plan.understanding = revision.change_summary
        self._set_design_proposal(project, plan, design, revision.design, requirements, plan.request, revision.change_summary)
        seeds = [ref for ref in plan.design_diff.get("changed", []) + plan.design_diff.get("removed", [])]
        self._plan_impact(project, plan, seeds, _design_refs(plan.design_diff))

    def _set_design_proposal(self, project: Project, plan: ChangePlan, old: DesignModel, new: DesignModel,
                             requirements: RequirementsDoc, instruction: str, summary: str) -> None:
        plan.proposed_design = new
        plan.design_diff = design_diff(old, new)
        self._step(plan, "architect", "Proposed design changes", summary)
        expected = self._expected_design_refs(project, plan)
        plan.unexpected_changes = unrequested_changes(old, new, instruction, expected)
        if any(plan.unexpected_changes.values()):
            names = plan.unexpected_changes["removed"] + plan.unexpected_changes["changed"]
            plan.risks.append("The Architect also touched elements the request does not name: " + ", ".join(names)
                              + ". Check them in the design diff before approving.")
            self._step(plan, "tool:revision-guard", "Flagged unrequested design edits", ", ".join(names), "warning")
        findings, _ = check_design(new, requirements)
        plan.findings = [f.model_dump() for f in findings]
        errors = [f for f in findings if f.severity == "error"]
        self._step(plan, "reviewer", "Checked the proposed design (rule-based)",
                   f"{len(errors)} error(s), {sum(f.severity == 'warning' for f in findings)} warning(s); the AI review was "
                   "not run (rules cover coverage and consistency; ask for an AI review if you want one)",
                   "warning" if errors else "ok")
        if errors:
            plan.risks.append(f"The proposed design has {len(errors)} blocking review finding(s): "
                              + "; ".join(f.message for f in errors[:3]))

    def _expected_design_refs(self, project: Project, plan: ChangePlan) -> set[str]:
        """Design elements the trace graph links to the requirements the change touches (they may legitimately change)."""
        seeds = plan.requirements_diff.get("changed", []) + plan.requirements_diff.get("removed", [])
        if not seeds:
            return set()
        trace = self.trace_of(project)
        known = {n["id"] for n in trace["nodes"]}
        result = impact(trace, [s for s in seeds if s in known])
        return {item["id"] for items in result["affected"].values() for item in items}

    def _analyze_code(self, project: Project, plan: ChangePlan) -> None:
        if self._manifest(project) is None:
            raise ChangeBlocked("no_code", "There is no generated code yet.")
        report = self._scan_drift(project, quiet=True)
        actionable = [i for i in report.items if i.severity != "info" and i.kind != "file_edited"]
        plan.findings = [i.model_dump() for i in report.items if i.severity != "info" or i.kind == "file_edited"]
        plan.understanding = (f"{len(actionable)} structural difference(s) between the design and the code, "
                              f"{len(report.edited_files)} file(s) edited by hand. Structure only: behaviour inside methods "
                              "is checked by the tests, not by this comparison.")
        self._step(plan, "tool:drift", "Compared design and code (AST)", plan.understanding,
                   "warning" if actionable or report.edited_files else "ok")
        plan.affected_files = sorted({i.path for i in report.items if i.path})
        plan.affected_classes = sorted({i.element.split(".")[0].removeprefix("class:") for i in actionable})
        plan.resolution_options = (["code_to_design", "design_to_code", "defer"] if actionable or report.edited_files
                                   else ["defer"])
        if not actionable and not report.edited_files:
            plan.risks.append("Code and design already match (structure). Close this change with “Defer”.")
        seeds = [f"file:{p}" for p in plan.affected_files] + [f"class:{c}" for c in plan.affected_classes]
        self._plan_impact(project, plan, seeds, set())

    async def _analyze_bug(self, project: Project, plan: ChangePlan) -> None:
        manifest = self._manifest(project)
        if manifest is None:
            raise ChangeBlocked("no_code", "There is no generated code to fix yet.")
        design, requirements = self._inputs(project)
        located = relevant_requirements(requirements, plan.request)
        self._step(plan, "tool:locate", "Matched the report to requirements",
                   ", ".join(f"{rid} ({score:.0%})" for rid, score in located) or "no requirement matches the wording", "info")
        report: TestReport = await self._run_tests(project)
        failing = [c for c in report.cases if c.outcome in ("failed", "error")]
        if report.error:
            self._step(plan, "tool:pytest", "Could not run the tests", report.error, "warning")
            plan.risks.append("The tests could not run, so the bug was not reproduced: " + report.error)
        else:
            self._step(plan, "tool:pytest", "Ran the tests to reproduce the bug",
                       f"{report.counts['passed']} passed, {len(failing)} failing" + (": " + ", ".join(c.name for c in failing[:5]) if failing else ""),
                       "warning" if failing else "info")
            if not failing:
                plan.risks.append("No existing test fails. The bug is not reproduced by the tests; the diagnosis relies on "
                                  "the description and the code. Add a test for it after the fix.")
        tools = self._toolbox(project, "tester")
        source_paths = {f.path for f in manifest.files if f.kind == "source" and f.path.endswith(".py")}
        shown = {p: t for p, t in self._sources(project).items() if p in source_paths}
        diag = await Tester(self._context(project)).diagnose(design, requirements, report, tools, shown, bug_report=plan.request)
        plan.understanding = f"{diag.classification.replace('_', ' ')}: {diag.explanation}"
        self._step(plan, "tester", "Diagnosed the bug", f"{diag.classification}; {diag.fix_summary}",
                   "ok" if diag.files else "warning")
        seeds = [rid for rid, _ in located] + [c.requirement_ids[0] for c in failing if c.requirement_ids]
        self._plan_impact(project, plan, sorted(set(seeds)), set())
        plan.affected_files = sorted({*plan.affected_files, *diag.suspect_files})
        plan.tests_to_run = sorted({*plan.tests_to_run, *(c.id for c in failing)})
        self._set_code_changes(project, plan, {f.path: f.content for f in diag.files
                                                if diag.classification in ("code_defect", "test_defect")}, "")
        if not plan.code_changes:
            plan.resolution_options = ["close"]
            plan.risks.append("No code change is proposed (" + diag.classification.replace("_", " ") + "). "
                              + ("Close the report, or change the design/requirements instead." if diag.classification != "environment"
                                 else "The environment needs attention; see the explanation."))

    async def _analyze_edit(self, project: Project, plan: ChangePlan) -> None:
        """A direct edit of named source files: find the files (never invent a path), prepare the edit without AI where
        it is mechanical (a comment with given text), otherwise one Developer call limited to those files. The result
        is a diff against the real file content; nothing is written before the developer approves it."""
        if self._manifest(project) is None:
            raise ChangeBlocked("no_code", "There is no generated code yet, so there is no file to edit. Generate the code "
                                "in P4 first, or describe the change as a requirement or design change.")
        writer = CodeWriter(project)
        files = writer.list_files()
        editable = [f for f in files if not f.startswith("tests/")]
        names = [plan.file_hint] if plan.file_hint else mentioned_files(plan.request)
        if not names:
            raise ChangeBlocked("choose_file", "The request does not name a file. Pick the file to edit.", editable[:40])
        match = resolve_files(names, files)
        if match.missing:
            raise ChangeBlocked("missing_file", f"{', '.join(match.missing)} was not found in the generated code. Nothing "
                                "was changed. Pick the file you meant, or describe the change differently.",
                                match.similar or editable[:40])
        if match.ambiguous:
            name, options = next(iter(match.ambiguous.items()))
            raise ChangeBlocked("ambiguous_file", f"Several files are called {name}. Pick the one you mean.", options)
        targets = match.resolved
        plan.affected_files = targets
        sources = {p: writer.read(p) for p in targets}
        unreadable = [p for p, t in sources.items() if t is None]
        if unreadable:
            raise ChangeBlocked("unsupported_file", f"{', '.join(unreadable)} cannot be read as text.")
        self._step(plan, "tool:files", "Found the file" + ("s" if len(targets) > 1 else ""), ", ".join(targets))
        proposed: dict[str, str] = {}
        edit = deterministic_edit(plan.request, targets[0], sources[targets[0]] or "") if len(targets) == 1 else None
        if edit is not None:
            proposed[targets[0]] = edit.content
            plan.edit_mode = "deterministic"
            plan.understanding = edit.description + " No architecture change is expected."
            self._step(plan, "tool:editor", "Prepared the edit without AI", edit.description)
        else:
            out = await Developer(self._context(project)).edit({p: t or "" for p, t in sources.items()}, plan.request,
                                                               self._toolbox(project, "engineer", 2))
            proposed = {f.path: f.content for f in out.files if f.path in sources}
            ignored = [f.path for f in out.files if f.path not in sources]
            if ignored:
                plan.risks.append("The Developer also returned files the request does not name; they were ignored: "
                                  + ", ".join(ignored))
            plan.edit_mode = "ai"
            plan.understanding = (f"A direct edit of {', '.join(targets)}, prepared by the Developer. No architecture change "
                                  "is expected; check the diff before applying.")
            self._step(plan, "engineer", "Proposed the edit", ", ".join(proposed) or "no change returned",
                       "ok" if proposed else "warning")
        self._set_code_changes(project, plan, proposed, "")
        if not plan.code_changes:
            raise ChangeBlocked("no_edit", "No file change could be prepared from this request. Describe the exact edit "
                                "(what to change, and where), or pick another kind of change.")
        cats = [{"category": c.category} for c in plan.code_changes]
        if is_trivial(cats):
            plan.impact = []
            self._step(plan, "tool:ast", "Compared the syntax trees (no AI)",
                       "Only comments, formatting, docstrings or annotations change: no behaviour or structure is affected, "
                       "so there is no impact on the design to trace.", "info")
        elif any(p.endswith(".py") for p in targets):
            self._plan_impact(project, plan, [f"file:{p}" for p in targets], set())

    async def _analyze_tests(self, project: Project, plan: ChangePlan) -> None:
        """Deterministic gap analysis first; one Tester call writes new tests only for the gaps found."""
        manifest = self._manifest(project)
        if manifest is None or not any(f.kind == "test" for f in manifest.files):
            raise ChangeBlocked("no_tests", "There are no generated tests yet; generate them in P5 first.")
        quality = self.test_quality_of(project)
        gaps = [g for g in quality.gaps if g.kind != "criterion_failing"][:12]
        from .tests_authoring import selected_gaps
        crits, named = selected_gaps(plan.request)
        if crits or named:   # targeted request from P5: only the gaps the developer selected (no full-suite rewrite)
            gaps = [g for g in quality.gaps if g.kind != "criterion_failing" and (
                (g.requirement_id, g.criterion) in crits or (g.requirement_id in named and g.requirement_id))][:12]
            if not gaps:
                plan.findings = [g.model_dump() for g in quality.gaps]
                plan.understanding = ("The selected criteria already have linked tests; there is no gap for new tests "
                                      "to close. " + quality.summary)
                self._step(plan, "tool:test-quality", "Analysed the selected criteria (no AI)", plan.understanding, "ok")
                plan.resolution_options = ["close"]
                plan.risks.append("No gap among the selected criteria. Close this change.")
                return
        plan.findings = [g.model_dump() for g in quality.gaps]
        plan.understanding = quality.summary
        self._step(plan, "tool:test-quality", "Analysed the test suite (no AI)", quality.summary,
                   "warning" if gaps else "ok")
        if not gaps:
            plan.resolution_options = ["close"]
            plan.risks.append("No gap found that new tests could close. Close this change.")
            return
        design, requirements = self._inputs(project)
        sources = self._sources(project)
        existing = sorted(f"{f.path}::{name}" for f in manifest.files if f.kind == "test" and f.path in sources
                          for name in requirement_markers(sources[f.path]))
        module = f"tests/integration/test_{plan.id.lower().replace('-', '_')}.py"
        suite = await Tester(self._context(project)).improve_tests(
            design, requirements, self._entry_note(design, manifest, sources),
            [f"[{g.severity}] {g.detail}" + (f" (at {g.location})" if g.location else "") for g in gaps], existing, module)
        files = {}
        for f in suite.files:
            path = sanitize_path(f.path, "")
            if path and path.startswith("tests/") and path.endswith(".py") and not path.endswith("conftest.py"):
                files[path] = f.content
        if suite.notes:
            self._step(plan, "tester", "Notes on the new tests", suite.notes, "info")
        self._set_code_changes(project, plan, files, "")
        self._step(plan, "tester", "Proposed new tests for the gaps", ", ".join(files) or "no test file returned",
                   "ok" if files else "warning")
        if not plan.code_changes:
            plan.resolution_options = ["close"]
            plan.risks.append("The Tester returned no usable test file.")
        plan.tests_to_run = [f"{p}" for p in files]

    # ------------------------------------------------------------------ impact (deterministic)

    def _plan_impact(self, project: Project, plan: ChangePlan, seeds: list[str], confirmed: set[str]) -> None:
        trace = self.trace_of(project)
        nodes = {n["id"]: n for n in trace["nodes"]}
        known = [s for s in seeds if s in nodes]
        result = impact(trace, known) if known else {"affected": {}}
        items: dict[str, ImpactItem] = {}
        for rid in [*plan.requirements_diff.get("added", []), *plan.requirements_diff.get("changed", []),
                    *plan.requirements_diff.get("removed", [])]:
            verb = "added" if rid in plan.requirements_diff.get("added", []) else "removed" if rid in plan.requirements_diff.get("removed", []) else "changed"
            items[rid] = ImpactItem(id=rid, type="requirement", label=nodes.get(rid, {}).get("label", rid), relation="confirmed",
                                    reason=f"{verb} by this change")
        for seed in known:
            if seed not in items:
                changed = seed in confirmed      # a design element the proposal edits is changed, not merely linked
                items[seed] = ImpactItem(id=seed, type=nodes[seed]["type"], label=nodes[seed]["label"],
                                         relation="confirmed" if changed else "direct",
                                         reason="changed by the proposal" if changed else "named by the request or the analysis")
        for group in result["affected"].values():
            for item in group:
                if item["id"] in items:
                    continue
                relation = "confirmed" if item["id"] in confirmed else item["relation"]
                items[item["id"]] = ImpactItem(id=item["id"], type=nodes[item["id"]]["type"], label=item["label"],
                                               relation=relation,  # type: ignore[arg-type]
                                               reason="changed by the proposal" if relation == "confirmed" else
                                               f"linked to the change ({'explicit reference' if relation == 'direct' else f'{item['distance']} links away'})")
        for ref in confirmed:
            if ref not in items:
                items[ref] = ImpactItem(id=ref, type=_type_of(ref), label=ref.split(":", 1)[-1], relation="confirmed",
                                        reason="added or changed by the proposal")
        plan.impact = sorted(items.values(), key=lambda i: ({"confirmed": 0, "direct": 1, "inferred": 2}[i.relation], i.type, i.id))

        # Code and tests the change reaches. Classes come from the design diff (confirmed) and the code nodes the trace
        # reaches; files come from the module map, so new classes land in the module of their layer.
        manifest = self._manifest(project)
        current = project.read("design", DesignModel)
        changed_classes = {ref.removeprefix("class:") for ref in confirmed if ref.startswith("class:")}
        reached = {i.id.removeprefix("code:").split(".")[0] for i in plan.impact if i.type == "code"}
        if plan.kind != "code":
            plan.affected_classes = sorted(changed_classes | (reached if plan.kind == "bug" else set()))
        maps = [module_map(d) for d in (current, plan.proposed_design) if d is not None]
        files = {m[c] for m in maps for c in plan.affected_classes if c in m}
        files |= {i.id.removeprefix("file:") for i in plan.impact if i.type == "file" and i.relation != "inferred"}
        if manifest is not None:
            known_files = {f.path for f in manifest.files}
            # Deployment files are never a modification target of a behaviour or design change (they are revalidated
            # after it); they were listed as "direct" through the component they deploy (observed in CH-2).
            deploy = {f.path for f in manifest.files if f.kind == "deploy"}
            files -= deploy
            plan.affected_files = sorted({*plan.affected_files, *(f for f in files if f in known_files or f.endswith(".py"))})
            disk = CodeWriter(project).disk_hashes()
            edited = [f.path for f in manifest.files if f.path in plan.affected_files and disk.get(f.path) not in (None, f.sha256)]
            if edited:
                plan.risks.append("Hand-edited files are affected: " + ", ".join(edited)
                                  + ". A code proposal for them shows your edits in the diff; nothing is overwritten silently.")
        if manifest is not None and plan.kind in ("requirement", "design"):
            self._plan_ui_impact(project, plan, manifest, current)
        req_ids = set(plan.requirements_diff.get("changed", [])) | set(plan.requirements_diff.get("removed", [])) | \
            {i.id for i in plan.impact if i.type == "requirement"}
        plan.tests_to_run = sorted({i.id for i in plan.impact if i.type == "test"}
                                   | {t for t in self._tests_for(project, req_ids)})
        proposed = plan.proposed_requirements or project.read("requirements", RequirementsDoc)
        functional = {r.id for r in proposed.requirements if r.type == "functional"} if proposed else set()
        # New functional requirements get tests; so does a changed one that no test covers yet (its new behaviour would
        # otherwise stay unverified, observed when an Analyst extends an existing requirement instead of adding one).
        uncovered = [r for r in plan.requirements_diff.get("changed", []) if r in functional and not self._tests_for(project, {r})]
        plan.tests_to_write = sorted({*(r for r in plan.requirements_diff.get("added", []) if r in functional), *uncovered})
        if manifest is not None and plan.kind in ("requirement", "design") and plan.requirements_diff.get("changed"):
            stale = [t for t in plan.tests_to_run if any(r in t for r in plan.requirements_diff["changed"])]
            if stale:
                plan.risks.append("Tests linked to changed requirements may assert the old behaviour; they run after the change.")
        self._step(plan, "tool:trace", "Computed the impact from the trace graph",
                   f"{sum(i.relation == 'confirmed' for i in plan.impact)} confirmed, "
                   f"{sum(i.relation == 'direct' for i in plan.impact)} direct, {sum(i.relation == 'inferred' for i in plan.impact)} inferred; "
                   f"{len(plan.affected_files)} file(s), {len(plan.tests_to_run)} test(s) to run", "info")

    def _plan_ui_impact(self, project: Project, plan: ChangePlan, manifest: CodeManifest, design: DesignModel | None) -> None:
        """A change the user should see reaches the code that renders the page, not only the classes the design diff
        edits: files with markup (also HTML/JS embedded in Python strings), the controllers that turn state into what
        the page reads, and the files that register the routes. When no such file exists, the plan says so."""
        plan.user_visible = user_visible(plan.request + " " + plan.understanding + " " + " ".join(
            r.statement for r in (plan.proposed_requirements.requirements if plan.proposed_requirements else [])
            if r.id in plan.requirements_diff.get("added", []) + plan.requirements_diff.get("changed", [])))
        plan.ui_files = []
        if not plan.user_visible:
            return
        sources = self._sources(project)
        deploy = {f.path for f in manifest.files if f.kind == "deploy"}
        surfaces = [s for s in ui_surface(sources) if s.path not in deploy]
        if not surfaces:
            plan.risks.append("The request asks for something the user should see, but Wingman found no file that renders "
                              "the user interface (no template, browser script or HTML in a Python string). The impact "
                              "may be incomplete: check the code diff, or name the file in the request.")
            self._step(plan, "tool:ui", "No user-interface file found", "The visible part of this change may be missing "
                       "from the plan.", "warning")
            return
        limit = 6
        plan.ui_files = [s.path for s in surfaces[:limit]]
        additions: dict[str, str] = {s.path: f"renders the user interface ({s.describe()})" for s in surfaces[:limit]}
        controllers = [c.name for c in (design.classes if design else []) if c.kind == "controller"]
        mapping = module_map(design) if design else {}
        for name in controllers:   # they turn the state into what the page reads (JSON or rendered values)
            if name not in plan.affected_classes:
                plan.affected_classes = sorted({*plan.affected_classes, name})
            if name in mapping and mapping[name] not in additions:
                additions[mapping[name]] = f"serves the page its data ({name})"
        for path in route_files(sources):
            if path not in deploy and path not in additions:
                additions[path] = "registers the routes the page calls"
        known = {i.id for i in plan.impact}
        for path, reason in additions.items():
            if f"file:{path}" not in known:
                plan.impact.append(ImpactItem(id=f"file:{path}", type="file", label=path, relation="direct", reason=reason))
        plan.affected_files = sorted({*plan.affected_files, *additions})
        if len(surfaces) > limit:
            plan.risks.append(f"{len(surfaces)} files render the user interface; only {limit} are part of this plan: "
                              + ", ".join(plan.ui_files) + ". Check whether the others need the change too.")
        self._step(plan, "tool:ui", "Included the user interface in the impact",
                   "; ".join(f"{p}: {r}" for p, r in additions.items()), "info")

    def _tests_for(self, project: Project, requirement_ids: set[str]) -> list[str]:
        manifest = self._manifest(project)
        if manifest is None or not requirement_ids:
            return []
        sources = self._sources(project)
        found = []
        for f in manifest.files:
            if f.kind == "test" and f.path in sources:
                for name, rids in requirement_markers(sources[f.path]).items():
                    if requirement_ids & set(rids):
                        found.append(f"test:{f.path}::{name}")
        return found

    # ------------------------------------------------------------------ applying the plan

    def _check_base(self, project: Project, plan: ChangePlan, names: tuple[str, ...]) -> list[str]:
        meta = project.meta()
        return [f"{n} v{plan.base_versions.get(n, 0)} → v{meta.versions.get(n, 0)}" for n in names
                if meta.versions.get(n, 0) != plan.base_versions.get(n, 0)]

    def _take_snapshot(self, project: Project, plan: ChangePlan, paths: list[str]) -> None:
        writer = CodeWriter(project)
        meta = project.meta()
        if plan.snapshot is None:
            plan.snapshot = Snapshot(versions=dict(meta.versions), approved_versions=dict(meta.approved_versions),
                                     taken_at=time.time())
        for path in paths:
            if path not in plan.snapshot.files:
                try:
                    plan.snapshot.files[path] = writer.read(path)
                except Exception:  # unsafe or unreadable path: never snapshot (and never written either)
                    continue

    async def _apply_change(self, project: Project, change_id: str, resolution: str | None) -> None:
        plan = self.get_change(project, change_id)
        conflicts = self._check_base(project, plan, ("requirements", "design", "code"))
        if conflicts:
            plan.error = "The project changed since this plan was made: " + ", ".join(conflicts) + ". Nothing was applied."
            self._move(project, plan, "conflict", "system", "Version conflict detected", plan.error, "failed")
            self._say(project, "system", f"{plan.id}: {plan.error} Analyse it again to get a current plan.", kind="notice")
            return
        plan.resolution = resolution or ""
        if plan.source == CONTINUATION:
            await self._apply_continuation(project, plan, resolution or "propose_code")
            return
        self._move(project, plan, "applying", "developer", "Approved the plan",
                   f"resolution: {resolution}" if resolution else "")
        self._take_snapshot(project, plan, plan.affected_files)
        try:
            if plan.kind == "code":
                await self._apply_resolution(project, plan, resolution or "defer")
                return
            if plan.kind == "bug":  # approval of a bug without a code change closes it
                self._finish(project, plan, "completed", "Closed without a code change", plan.understanding)
                return
            await self._write_proposals(project, plan)
            if self._manifest(project) is None:
                meta = project.meta()
                if meta.phases["code"].status in ("locked", "stale"):
                    self._phase(project, "code", "active", "Ready to generate code")
                self._finish(project, plan, "completed", "Applied",
                             "No code exists yet, so nothing else needed changing. Generate the code in P4.")
                return
            await self._propose_code(project, plan)
            if plan.code_changes:
                self._account(project, plan)
                self._move(project, plan, "awaiting_code_approval", "system", "Code diff ready for your review",
                           "Requirements and design are applied. The code is unchanged until you approve the diff.")
                self._say(project, "system", f"**{plan.id}**: the code change is ready for review in the Change Studio.",
                          kind="notice", payload={"change_id": plan.id})
            else:
                await self._verify_change(project, plan)
        except Exception as e:
            self._fail_plan(project, plan, e)
            raise

    async def _apply_continuation(self, project: Project, plan: ChangePlan, resolution: str) -> None:
        """Gate 1 of a continuation writes nothing: the design is already approved. It either asks the Developer for a
        focused diff (gate 2 decides about the files) or keeps the code after a structure check."""
        meta = project.meta()
        if meta.approved_versions.get("design", 0) != plan.design_to:
            plan.error = (f"The approved design is now v{meta.approved_versions.get('design', 0)}, not v{plan.design_to}. "
                          "Nothing was applied; analyse the plan again.")
            self._move(project, plan, "conflict", "system", "Version conflict detected", plan.error, "failed")
            return
        keep = resolution == "keep_code"
        self._move(project, plan, "applying", "developer", "Kept the code as it is" if keep else "Requested the code proposal",
                   "" if keep else "One Developer call for the affected modules; nothing is written before the diff gate.")
        self._take_snapshot(project, plan, plan.affected_files)
        try:
            if keep:
                await self._keep_code(project, plan)
                return
            await self._propose_code(project, plan)
        except Exception as e:
            self._fail_plan(project, plan, e)
            raise
        self._account(project, plan)
        if plan.code_changes:
            self._move(project, plan, "awaiting_code_approval", "system", "Code diff ready for your review",
                       f"Design v{plan.design_to} is already approved. The code is unchanged until you approve the diff.")
            self._say(project, "system", f"**{plan.id}**: the code update for design v{plan.design_to} is ready for review "
                      "in the Change Studio.", kind="notice", payload={"change_id": plan.id})
        else:
            plan.error = ("The Developer proposed no file change. Nothing was written. Try again, or keep the code if it "
                          "already does what the design says.")
            self._move(project, plan, "failed", "engineer", "No code change proposed", plan.error, "warning")

    def _fail_plan(self, project: Project, plan: ChangePlan, error: Exception) -> None:
        plan.error = str(error)[:500] or error.__class__.__name__
        plan.partial = bool(plan.applied)
        self._account(project, plan)
        detail = (f"Written before the failure: {', '.join(plan.applied)}. Restore the change to return to the state before it."
                  if plan.applied else "Nothing was written.")
        if plan.can_move_to("failed"):
            self._move(project, plan, "failed", "system", "Failed: " + plan.error[:160], detail, "failed")
        else:
            self._step(plan, "system", "Failed: " + plan.error[:160], detail, "failed")
            plan.status = "failed"  # type: ignore[assignment]
            self._save_plan(project, plan)

    async def _write_proposals(self, project: Project, plan: ChangePlan) -> None:
        """Requirements and design are written through the normal versioned paths, and count as approved."""
        meta = project.meta()
        if plan.proposed_requirements is not None and any(plan.requirements_diff.values()):
            version = self._save_requirements(project, plan.proposed_requirements, agent="analyst",
                                              summary=f"{plan.id}: {plan.understanding}"[:200])
            meta = project.meta()
            meta.approved_versions["requirements"] = version
            project.save_meta(meta)
            self._phase(project, "requirements", "approved", f"Version {version} approved with {plan.id}")
            plan.applied.append(f"requirements v{version}")
            self._step(plan, "system", f"Wrote requirements v{version}")
            self._save_plan(project, plan)
        if plan.proposed_design is not None and any(plan.design_diff.values()):
            version = await self._save_design(project, plan.proposed_design, agent="architect",
                                              summary=f"{plan.id}: {plan.understanding}"[:200])
            requirements = project.read("requirements", RequirementsDoc)
            report = await DesignReviewer(self._context(project)).review(plan.proposed_design, requirements, semantic=False)
            earlier = project.read("review", ReviewReport)
            if earlier is not None:   # the AI review still refers to the design version it examined
                report.ai_design_version, report.ai_reviewed_at = earlier.ai_design_version, earlier.ai_reviewed_at
            project.write("review", report, agent="reviewer", summary=f"{plan.id}: {report.summary}")
            meta = project.meta()
            meta.approved_versions["design"] = version
            project.save_meta(meta)
            self._phase(project, "design", "approved", f"Version {version} approved with {plan.id}")
            self._phase(project, "refinement", "approved", "Design approved")
            plan.applied.append(f"design v{version}")
            self._step(plan, "system", f"Wrote design v{version} and re-rendered the diagrams",
                       f"{len(report.errors)} rule finding(s) of severity error" if report.errors else "")
            self._save_plan(project, plan)

    async def _propose_code(self, project: Project, plan: ChangePlan) -> None:
        """Targeted code change: only the modules of the affected classes, with only their requirements."""
        design, requirements = self._inputs(project)
        classes = [c for c in plan.affected_classes if c in {k.name for k in design.classes}]
        mapping = module_map(design)
        paths = sorted({mapping[c] for c in classes if c in mapping}
                       | {p for p in plan.affected_files if p.endswith(".py") and not p.startswith("tests/")}
                       | set(plan.ui_files))
        if not paths:
            self._step(plan, "system", "No module needs a code change", "The change touches no class of the design.", "info")
            return
        writer = CodeWriter(project)
        files = {p: (writer.read(p) or "") for p in paths}
        instruction = ("Implement this approved change, touching as little as possible.\nRequest: " + plan.request
                       + "\nWhat changed in the design: " + _diff_line(plan.design_diff)
                       + ("\nRequirement changes: " + _diff_line(plan.requirements_diff) if any(plan.requirements_diff.values()) else ""))
        if plan.proposed_requirements is not None:
            touched = set(plan.requirements_diff.get("added", [])) | set(plan.requirements_diff.get("changed", []))
            statements = [f"{r.id}: {r.statement}" + (" Acceptance: " + "; ".join(r.acceptance_criteria) if r.acceptance_criteria else "")
                          for r in plan.proposed_requirements.requirements if r.id in touched]
            if statements:
                instruction += "\nThe new or changed requirements, verbatim:\n- " + "\n- ".join(statements)
        if plan.ui_files:
            instruction += ("\nThe user must SEE this change. The page is rendered by: " + ", ".join(plan.ui_files)
                            + ". Update that markup/script (also HTML or JavaScript inside Python strings) and the data the "
                            "page reads (controllers, route handlers), so the new information is actually displayed and "
                            "updated after every action. Keep all other markup and behaviour unchanged.")
        out = await Developer(self._context(project)).revise(design, requirements, files, instruction, classes or list(mapping),
                                                             self._toolbox(project, "engineer", 2))
        pkg = package_name(design)
        existing = set(writer.list_files())
        allowed, ignored = {}, []
        for f in out.files:
            path = sanitize_path(f.path, pkg) or f.path
            # the requested modules, or a NEW module of the package (a new class may need one); never other files
            if path in paths or (path.startswith(f"{pkg}/") and path not in existing and not path.startswith("tests/")):
                allowed[path] = f.content
            else:
                ignored.append(f.path)
        if ignored:
            plan.risks.append("The Developer also returned files outside the requested modules; they are not part of "
                              "the diff: " + ", ".join(ignored[:6]))
        self._set_code_changes(project, plan, allowed, pkg)
        if plan.ui_files and plan.code_changes and not {c.path for c in plan.code_changes} & set(plan.ui_files):
            plan.risks.append("This diff does not change the user interface (" + ", ".join(plan.ui_files) + "), so the "
                              "change cannot be visible yet. Reject it, or approve it knowingly: verification will fail.")
            self._step(plan, "tool:ui", "The diff leaves the user interface unchanged", ", ".join(plan.ui_files), "warning")
        if out.deviations:
            plan.risks.append("The Developer reports deviations: " + "; ".join(d.message for d in out.deviations[:4]))
        self._step(plan, "engineer", "Proposed a targeted code change",
                   f"{len(plan.code_changes)} of {len(paths)} module(s) changed" if plan.code_changes
                   else "The Developer returned no file changes", "ok" if plan.code_changes else "warning")

    def _set_code_changes(self, project: Project, plan: ChangePlan, files: dict[str, str], package: str) -> None:
        writer = CodeWriter(project)
        manifest = self._manifest(project) or CodeManifest()
        recorded = {f.path: f.sha256 for f in manifest.files}
        disk = writer.disk_hashes()
        changes = []
        for raw, content in files.items():
            path = sanitize_path(raw, package) if package else sanitize_path(raw, "")
            if not path:
                plan.risks.append(f"{raw}: unsafe path, ignored")
                continue
            try:
                before = writer.read(path)
            except Exception:
                plan.risks.append(f"{raw}: unsafe path, ignored")
                continue
            if before is not None and sha(before) == sha(content):
                continue
            cat = categorize(path, before, content)
            changes.append(CodeChange(path=path, content=content, diff=writer.preview(path, content), new_file=before is None,
                                      base_sha=sha(before) if before is not None else "",
                                      hand_edited=before is not None and disk.get(path) not in (None, recorded.get(path)),
                                      category=cat["category"], summary=cat["summary"], flags=cat["flags"]))
        changes.sort(key=lambda c: (CHANGE_ORDER.get(c.category, 9), c.path))
        plan.code_changes = changes
        plan.code_base_version = project.meta().versions.get("code", 0)
        plan.code_design_version = project.meta().versions.get("design", 0)
        if changes:
            design = project.read("design", DesignModel)
            merged = {**self._sources(project), **{c.path: c.content for c in changes}}
            src = {p: t for p, t in merged.items() if p.endswith(".py") and not p.startswith("tests/")}
            left = [i for i in compare_design_code(design, parse_sources(src), set(manifest.known_extras))
                    if i.severity == "error"] if design else []
            plan.code_note = (f"After this diff the code would match the design structurally."
                              if not left else f"After this diff {len(left)} blocking structural difference(s) would remain: "
                              + "; ".join(i.detail for i in left[:4]))
            if left:
                plan.risks.append(plan.code_note)

    async def _apply_change_code(self, project: Project, change_id: str) -> None:
        plan = self.get_change(project, change_id)
        meta = project.meta()
        if meta.versions.get("code", 0) != plan.code_base_version:
            plan.error = (f"The code changed since the diff was made (v{plan.code_base_version} → v{meta.versions.get('code', 0)}). "
                          "Nothing was written.")
            self._move(project, plan, "conflict", "system", "Version conflict detected", plan.error, "failed")
            return
        if plan.code_design_version and meta.versions.get("design", 0) != plan.code_design_version:
            plan.error = (f"The design changed since the diff was made (v{plan.code_design_version} → "
                          f"v{meta.versions.get('design', 0)}). Nothing was written; analyse the change again.")
            self._move(project, plan, "conflict", "system", "Version conflict detected", plan.error, "failed")
            return
        writer = CodeWriter(project)
        for change in plan.code_changes:  # a file edited after the diff was shown would otherwise be overwritten unseen
            current = writer.read(change.path)
            now = sha(current) if current is not None else ""
            if now != change.base_sha:
                plan.error = f"{change.path} changed after the diff was made. Nothing was written; analyse the change again."
                self._move(project, plan, "conflict", "system", "File changed after review", plan.error, "failed")
                return
        self._move(project, plan, "applying", "developer", "Approved the code diff",
                   ", ".join(c.path for c in plan.code_changes))
        self._take_snapshot(project, plan, [c.path for c in plan.code_changes])
        try:
            manifest = self._manifest(project) or CodeManifest()
            existing = {f.path: f for f in manifest.files}
            files = {c.path: c.content for c in plan.code_changes}
            infos = {p: {"kind": existing[p].kind, "layer": existing[p].layer, "elements": existing[p].elements,
                         "requirement_ids": existing[p].requirement_ids} if p in existing else
                     {"kind": "test" if p.startswith("tests/") else "source", "layer": "change", "elements": [], "requirement_ids": []}
                     for p in files}
            origin = "tester" if plan.kind == "bug" else "maintainer"
            manifest, notes = self._store_files(project, files, infos, overwrite=True, origin=origin, manifest=manifest)
            # test files a change writes belong to that change: a later suite regeneration keeps them
            manifest.change_tests = sorted(set(manifest.change_tests) | {p for p in files if p.startswith("tests/")})
            design = project.read("design", DesignModel)
            src = {p: t for p, t in self._sources(project).items() if p.endswith(".py") and not p.startswith("tests/")}
            if design is not None:
                from .models.code import Deviation
                manifest.deviations = [Deviation(element=i.element, severity=i.severity, message=i.detail)
                                       for i in compare_design_code(design, parse_sources(src), set(manifest.known_extras))
                                       if i.severity == "error"]
            code_was_approved = project.meta().phases["code"].status == "approved"
            version = self._save_manifest(project, manifest, origin, f"{plan.id}: {plan.request}"[:200],
                                          implements_design=plan.kind in ("requirement", "design", "code"))
            meta = project.meta()
            if plan.kind != "edit":
                meta.basis["code"] = meta.versions.get("design", 0)
            if plan.kind != "edit" or code_was_approved:  # an edit never approves code that was not approved before
                meta.approved_versions["code"] = version
            project.save_meta(meta)
            plan.applied.append(f"code v{version} ({len(files)} file(s))")
            by_path = {c.path: c for c in plan.written_changes}
            by_path.update({c.path: c for c in plan.code_changes})
            plan.written_changes = list(by_path.values())
            self._step(plan, "tool:writer", f"Wrote {len(files)} file(s) through the guarded writer",
                       "; ".join(notes) if notes else ", ".join(files))
            self._save_plan(project, plan)
            if plan.tests_to_write and not plan.tests_written and any(f.kind == "test" for f in manifest.files):
                await self._write_change_tests(project, plan)
            if plan.kind != "edit" or code_was_approved:
                self._phase(project, "code", "approved", f"Updated by {plan.id}")
            if plan.kind != "edit":
                self._close_continuations(project, f"the code now implements design v{project.meta().versions.get('design', 0)} "
                                                   f"({plan.id})")
            await self._verify_change(project, plan)
        except Exception as e:
            self._fail_plan(project, plan, e)
            raise

    async def _write_change_tests(self, project: Project, plan: ChangePlan) -> None:
        design, requirements = self._inputs(project)
        manifest = self._manifest(project)
        module = f"tests/test_{plan.id.lower().replace('-', '_')}.py"
        entry = self._entry_note(design, manifest, self._sources(project))
        suite = await Tester(self._context(project)).write_tests_for(design, requirements, entry, plan.tests_to_write, module)
        files = {}
        for f in suite.files:
            path = sanitize_path(f.path, "")
            if path and path.startswith("tests/") and path.endswith(".py") and not path.endswith("conftest.py"):
                files[path] = f.content
        if not files:
            self._step(plan, "tester", "Wrote no new tests", "The Tester returned no test file for "
                       + ", ".join(plan.tests_to_write) + "; these requirements stay unverified.", "warning")
            return
        self._take_snapshot(project, plan, list(files))
        infos = {p: {"kind": "test", "layer": "tests", "elements": [],
                     "requirement_ids": sorted({r for ids in requirement_markers(t).values() for r in ids})} for p, t in files.items()}
        manifest, notes = self._store_files(project, files, infos, overwrite=False, origin="tester", manifest=manifest)
        version = self._save_manifest(project, manifest, "tester", f"{plan.id}: tests for {', '.join(plan.tests_to_write)}")
        plan.applied.append(f"tests ({', '.join(files)})")
        plan.tests_written = True
        manifest = self._manifest(project)
        manifest.change_tests = sorted(set(manifest.change_tests) | set(files))
        project.amend("code", manifest)
        self._step(plan, "tester", f"Wrote tests for {', '.join(plan.tests_to_write)}", ", ".join(files) + (f"; {'; '.join(notes)}" if notes else ""))
        meta = project.meta()
        meta.approved_versions["code"] = version
        project.save_meta(meta)

    async def _apply_resolution(self, project: Project, plan: ChangePlan, resolution: str) -> None:
        if resolution == "defer":
            self._record_change(project, "defer", f"{plan.id}: reconciliation deferred")
            self._finish(project, plan, "completed", "Deferred", "The differences stay listed in Maintenance; nothing changed.")
            return
        if resolution == "code_to_design":
            before = project.meta().versions.get("design", 0)
            await self._reconcile(project, "code_to_design", None)
            after = project.meta().versions.get("design", 0)
            if after != before:
                plan.applied.append(f"design v{after} (from code)")
                self._step(plan, "tool:drift", "Updated the design from the code (deterministic, no AI)",
                           f"Design v{after} waits for your review and approval in Architecture; nothing was approved.",
                           "info")
            else:
                self._step(plan, "tool:drift", "Nothing to take over from the code",
                           "The code has no structural difference the design does not already describe.", "info")
            self._save_plan(project, plan)
            await self._verify_change(project, plan)
            return
        # design_to_code: a targeted Developer proposal, reviewed as a diff like every other code change
        report = project.read("drift", DriftReport)
        items = [i for i in report.structural if i.severity != "info"] if report else []
        plan.affected_classes = sorted({i.element.split(".")[0].removeprefix("class:") for i in items})
        await self._propose_code(project, plan)
        if plan.code_changes:
            self._account(project, plan)
            self._move(project, plan, "awaiting_code_approval", "system", "Code diff ready for your review")
        else:
            self._move(project, plan, "verifying", "system", "Checked the proposal")
            self._finish(project, plan, "verification_failed", "No code change proposed",
                         "The Developer returned no file change, so the differences remain. Try again, or update the design from the code.",
                         "warning")

    # ------------------------------------------------------------------ verification and restore

    async def _verify_change(self, project: Project, plan: ChangePlan) -> None:
        self._move(project, plan, "verifying", "system", "Verification started")
        manifest = self._manifest(project)
        has_tests = manifest is not None and any(f.kind == "test" for f in manifest.files)
        before = project.read("testrun", TestReport) if has_tests else None
        if plan.baseline_failures is None:
            # The first verification: the latest run is from before the plan wrote code. A repair's verification keeps
            # this baseline, so failures the change caused never turn into "already failing".
            plan.baseline_failures = sorted({c.id for c in before.cases if c.outcome in ("failed", "error")} if before else set())
        baseline = set(plan.baseline_failures)
        comment_only = plan.kind == "edit" and bool(plan.code_changes) and all(c.category == "comments" for c in plan.code_changes)
        reuse = self._currency(project, before) if (comment_only and before is not None and before.cases) else None
        if reuse is not None and reuse.valid:
            report = None
        else:
            reuse = None
            report = await self._run_tests(project) if has_tests else None
        drift = self._scan_drift(project, quiet=True) if manifest is not None else None
        structural = len([i for i in drift.items if i.severity != "info" and i.kind != "file_edited"]) if drift else 0
        meta = project.meta()
        v = Verification(ran_at=time.time(), code_version=meta.versions.get("code", 0), structural_differences=structural)
        changed_source = [c for c in plan.code_changes if c.path.endswith(".py") and not c.path.startswith("tests/")]
        if changed_source and plan.kind in ("design", "requirement", "code", "bug"):
            check = await self._smoke(project)
            v.smoke, v.smoke_detail = check.status, check.detail
            self._step(plan, "tool:smoke", {"passed": "The application starts", "failed": "The application does not start",
                                            "environment": "Start check blocked by the environment",
                                            "inconclusive": "Start check inconclusive"}.get(check.status, "Start check not run"),
                       check.detail, {"passed": "ok", "failed": "failed"}.get(check.status, "info"))
        v.new_symbols, v.untested_symbols = self._new_behaviour(project, plan)
        if plan.user_visible and plan.kind in ("requirement", "design"):
            # A change the user should see is only complete when a file that renders the page changed (deterministic;
            # it shows that the page was updated, the tests and the acceptance checks show whether it works).
            written = {c.path for c in (plan.written_changes or plan.code_changes)}
            v.ui_files_changed = sorted(written & set(plan.ui_files))
            v.ui_check = "not_found" if not plan.ui_files else "updated" if v.ui_files_changed else "unchanged"
            self._step(plan, "tool:ui", {"updated": "The user interface was updated",
                                         "unchanged": "The user interface was not changed",
                                         "not_found": "No user-interface file to check"}[v.ui_check],
                       ", ".join(v.ui_files_changed) if v.ui_files_changed else
                       ("The change cannot be visible: none of " + ", ".join(plan.ui_files) + " changed.") if plan.ui_files else
                       "Wingman found no file that renders the page; check the visible result yourself.",
                       {"updated": "ok", "unchanged": "failed"}.get(v.ui_check, "warning"))
        if plan.kind == "edit":
            writer = CodeWriter(project)
            for change in plan.code_changes:
                (v.files_checked if writer.read(change.path) == change.content else v.files_mismatch).append(change.path)
            self._step(plan, "tool:files", "Re-read the edited files",
                       ("The approved text is on disk: " + ", ".join(v.files_checked)) if not v.files_mismatch
                       else "Differs from the approved diff: " + ", ".join(v.files_mismatch),
                       "ok" if not v.files_mismatch else "failed")
        rids = set(plan.requirements_diff.get("added", [])) | set(plan.requirements_diff.get("changed", [])) | \
            {i.id for i in plan.impact if i.type == "requirement"}
        if reuse is not None:
            counts = before.counts
            v.evidence, v.evidence_note = "reused", (
                "The tests were not re-run: the edit changes only comments or formatting (identical Python syntax tree). "
                + reuse.reason)
            v.runner, v.passed, v.failed, v.errors = before.runner, counts["passed"], counts["failed"], counts["error"]
            v.failing_tests = [c.id for c in before.cases if c.outcome in ("failed", "error")]
            v.preexisting_failures = list(v.failing_tests)
            v.code_version = before.code_version
            for rid in sorted(rids):
                v.affected_requirements[rid] = "unverified"
        elif report is not None:
            counts = report.counts
            v.evidence = "executed" if report.cases else "not_run"
            v.tests_ran = bool(report.cases)
            v.runner, v.passed, v.failed, v.errors = report.runner, counts["passed"], counts["failed"], counts["error"]
            v.failing_tests = [c.id for c in report.cases if c.outcome in ("failed", "error")]
            v.preexisting_failures = [t for t in v.failing_tests if t in baseline]
            local = local_roots(CodeWriter(project).list_files())
            for rid in sorted(rids):
                cases = [c for c in report.cases if rid in c.requirement_ids]
                v.affected_requirements[rid] = "unverified" if not cases else \
                    {"failing": "failing", "verified": "verified"}.get(outcome_status(cases, local), "unverified")
            if report.error:
                v.note = report.error
        else:
            v.evidence = "not_run"
            v.affected_requirements = {rid: "unverified" for rid in sorted(rids)}
            v.note = "No tests exist yet, so behaviour is unverified." if manifest is not None else "No code exists yet."
        plan.verification = v
        new_failures = [t for t in v.failing_tests if t not in baseline]
        if reuse is not None:
            self._step(plan, "tool:evidence", f"Tests not re-run; the previous run (code v{before.code_version}) still applies",
                       v.evidence_note, "info")
        self._step(plan, "tool:pytest" if report else "system",
                   f"Tests: {v.passed} passed, {v.failed + v.errors} failing" if v.tests_ran else
                   f"Tests: {v.passed} passed on code v{before.code_version} (reused, not re-run)" if reuse is not None else
                   "No tests ran",
                   (f"{len(v.preexisting_failures)} of them already failed before this change; "
                    f"{len(new_failures)} new failure(s). " if v.preexisting_failures else "") + v.note,
                   "ok" if v.tests_ran and not new_failures and not v.preexisting_failures else "warning")
        self._step(plan, "tool:drift", f"Structure: {structural} difference(s) between design and code", "",
                   "ok" if not structural else "warning")
        not_run = has_tests and report is not None and not v.tests_ran
        failed = (report is not None and v.tests_ran and bool(new_failures)) or structural > 0 or bool(v.files_mismatch) \
            or v.smoke == "failed" or not_run or v.ui_check == "unchanged"
        if v.untested_symbols:
            self._step(plan, "tool:tests", "New behaviour without a test",
                       f"No test refers to {', '.join(v.untested_symbols)}. The regression suite passing does not show that "
                       "it works; add a requirement (P1) or a test for it.", "warning")
        if report is not None and report.ok:
            meta = project.meta()
            meta.approved_versions["tests"] = meta.versions.get("testrun", 0)
            project.save_meta(meta)
            self._phase(project, "tests", "approved", f"{v.passed} passed after {plan.id}")
        v.deployment = await self._revalidate_deployment(project, plan)
        if plan.kind == "tests" and report is not None and report.ok:
            await self._run_mutation(project, 8)
            mutation = project.read("mutation", MutationReport)
            if mutation is not None:
                s = mutation.summary()
                self._step(plan, "tool:mutation", f"Mutation testing: {s['killed']} of {s['evaluated']} evaluated mutants "
                           "detected by a failing test", mutation.headline(),
                           "ok" if s["evaluated"] and not s["survived"] and not s["unresolved"] else "warning")
        self._record_change(project, f"change_{plan.kind}", f"{plan.id}: {plan.request[:180]}",
                            artefacts=plan.applied)
        self._account(project, plan)
        if failed:
            self._finish(project, plan, "verification_failed", "Verification failed",
                         (f"{', '.join(v.files_mismatch)}: not the approved text. " if v.files_mismatch else "")
                         + (f"{len(new_failures)} test(s) fail that passed before. " if new_failures else "")
                         + (f"{structural} structural difference(s) remain. " if structural else "")
                         + (f"The application does not start: {v.smoke_detail} " if v.smoke == "failed" else "")
                         + (f"The tests could not run, so the change is unverified: {v.note or 'no results'}. " if not_run else "")
                         + ("The user interface was not changed, so the change cannot be visible. " if v.ui_check == "unchanged" else "")
                         + "Repair it (the Tester diagnoses the failures), or restore the previous state.", "warning")
        elif plan.kind == "edit":
            self._finish(project, plan, "completed", "File edit applied",
                         "The changed lines were verified on disk. "
                         + ((f"The tests ran after the edit: {v.passed} passed; {len(v.preexisting_failures)} were already "
                             "failing before it, no new failure." if v.preexisting_failures else
                             f"The tests ran after the edit: {v.passed} passed.")
                            if v.tests_ran else
                            f"Tests not re-run: only comments or formatting changed, so the previous run ({v.passed} passed"
                            + (f", {len(v.failing_tests)} already failing" if v.failing_tests else "")
                            + f" on code v{v.code_version}) still applies." if reuse is not None else
                            "Behavioural tests were not run" + (" (no tests exist yet)." if not has_tests else "."))
                         + (" The deployment was revalidated." if v.deployment == "validated" else ""))
        else:
            unverified = [r for r, s in v.affected_requirements.items() if s != "verified"]
            self._finish(project, plan, "completed", "Completed",
                         (f"The tests ran after the change: {v.passed} passed (regression suite), and the code matches the "
                          "design (structure)."
                          + (f" {', '.join(unverified)} has no passing test of its own yet." if unverified else "")
                          + (f" New behaviour without a test: {', '.join(v.untested_symbols)}." if v.untested_symbols else ""))
                         if v.tests_ran else v.note)

    def _new_behaviour(self, project: Project, plan: ChangePlan) -> tuple[list[str], list[str]]:
        """Public classes, methods and functions the change added (syntax trees before/after, from the snapshot), and
        those no test file refers to by name. A name match is a weak signal of a test, never proof of coverage; its
        absence is a reliable sign that nothing tests the new behaviour directly."""
        from .tools.pyast import parse_module
        before_files = plan.snapshot.files if plan.snapshot else {}
        writer = CodeWriter(project)
        added: list[str] = []
        for change in plan.code_changes:
            if not change.path.endswith(".py") or change.path.startswith("tests/"):
                continue
            old = parse_module(change.path, before_files.get(change.path) or "")
            new = parse_module(change.path, writer.read(change.path) or "")
            for name, cls in new.classes.items():
                if name.startswith("_"):
                    continue
                if name not in old.classes:
                    added.append(name)
                    continue
                added += [f"{name}.{m}" for m in cls.methods if not m.startswith("_") and m not in old.classes[name].methods]
            added += [f for f in new.functions if not f.startswith("_") and f not in old.functions and f != "main"]
        if not added:
            return [], []
        manifest = self._manifest(project)
        tests = " ".join(t for p, t in self._sources(project).items()
                         if p.startswith("tests/") or any(f.path == p and f.kind == "test" for f in (manifest.files if manifest else [])))
        untested = [s for s in added if not re.search(r"\b" + re.escape(s.split(".")[-1]) + r"\b", tests)]
        return added, untested

    async def _revalidate_deployment(self, project: Project, plan: ChangePlan) -> str:
        """An existing deployment never vouches for new code: rebuild and start it again (no AI), or mark it stale."""
        from .models.code import DeployReport
        from .tools import sandbox
        report = project.read("deploy", DeployReport)
        code_version = project.meta().versions.get("code", 0)
        if report is None or report.spec is None:
            return "not_applicable"
        if report.verified and report.code_version == code_version:
            return "validated"
        status = await sandbox.docker_status(self.settings.sandbox_image)
        if not status.available:
            self._mark_stale(project, ["deploy"], f"Code changed by {plan.id}; validate the container again")
            self._step(plan, "tool:docker", "Deployment not revalidated", status.detail, "warning")
            return "unavailable"
        await self._validate_deploy(project)
        report = project.read("deploy", DeployReport)
        ok = report is not None and report.verified and report.code_version == code_version
        self._step(plan, "tool:docker", "Rebuilt and started the container for the new code" if ok else "Container check failed",
                   "; ".join(f"{c.name}: {c.status}" for c in report.checks if c.status != "passed") if report else "",
                   "ok" if ok else "warning")
        return "validated" if ok else "failed"

    def _finish(self, project: Project, plan: ChangePlan, status: str, action: str, detail: str, step_status: str = "ok") -> None:
        self._move(project, plan, status, "system", action, detail, step_status)
        self._say(project, "system", f"**{plan.id}** {action.lower()}. {detail}",
                  kind="approval" if status == "completed" else "notice", payload={"change_id": plan.id})

    async def _repair_change(self, project: Project, change_id: str) -> None:
        plan = self.get_change(project, change_id)
        plan.repair_rounds += 1
        self._move(project, plan, "analyzing", "system", f"Repair round {plan.repair_rounds}")
        try:
            design, requirements = self._inputs(project)
            report = project.read("testrun", TestReport)
            manifest = self._manifest(project)
            tools = self._toolbox(project, "tester")
            source_paths = {f.path for f in manifest.files if f.kind in ("source", "test") and f.path.endswith(".py")}
            shown = {p: t for p, t in self._sources(project).items() if p in source_paths and
                     (p in plan.affected_files or not p.startswith("tests/"))}
            diag = await Tester(self._context(project)).diagnose(design, requirements, report or TestReport(runner="unavailable"),
                                                                 tools, shown, bug_report=f"After change {plan.id} ({plan.request}).")
            self._step(plan, "tester", "Diagnosed the failures", f"{diag.classification}: {diag.explanation}"[:600],
                       "ok" if diag.files else "warning")
            self._set_code_changes(project, plan, {f.path: f.content for f in diag.files
                                                    if diag.classification in ("code_defect", "test_defect")}, "")
        except Exception as e:
            self._fail_plan(project, plan, e)
            raise
        self._account(project, plan)
        if plan.code_changes:
            self._move(project, plan, "awaiting_code_approval", "system", "Repair diff ready for your review")
        else:  # the applied state is unchanged: back to "verification failed", never a generic failure
            plan.error = "The Tester proposed no file change. Look at the failures yourself, or restore the change."
            self._move(project, plan, "verification_failed", "system", "No repair proposed", plan.error, "warning")

    async def _restore_change(self, project: Project, change_id: str) -> None:
        plan = self.get_change(project, change_id)
        snap = plan.snapshot
        meta = project.meta()
        restored: list[str] = []
        wrote = self._written_versions(plan)
        if "requirements" in wrote and snap.versions.get("requirements") and meta.versions.get("requirements") != snap.versions["requirements"]:
            old = project.version("requirements", snap.versions["requirements"], RequirementsDoc)
            if old is not None:
                v = self._save_requirements(project, old, agent="developer", summary=f"Restored the state before {plan.id}")
                restored.append(f"requirements v{v}")
                meta = project.meta()
                if snap.approved_versions.get("requirements") == snap.versions["requirements"]:
                    meta.approved_versions["requirements"] = v
                    project.save_meta(meta)
                    self._phase(project, "requirements", "approved", f"Restored before {plan.id}")
                else:   # it was not approved before the plan: the approval the plan wrote is undone with it
                    meta.approved_versions["requirements"] = snap.approved_versions.get("requirements", 0)
                    project.save_meta(meta)
                    self._phase(project, "requirements", "review", f"Restored before {plan.id}; not approved")
        if "design" in wrote and snap.versions.get("design") and project.meta().versions.get("design") != snap.versions["design"]:
            old_design = project.version("design", snap.versions["design"], DesignModel)
            if old_design is not None:
                v = await self._save_design(project, old_design, agent="developer", summary=f"Restored the state before {plan.id}")
                restored.append(f"design v{v}")
                old_review = project.version("review", snap.versions.get("review", 0), ReviewReport) if snap.versions.get("review") else None
                if old_review is not None:
                    project.write("review", old_review, agent="developer", summary=f"Restored before {plan.id}")
                meta = project.meta()
                if snap.approved_versions.get("design") == snap.versions["design"]:
                    meta.approved_versions["design"] = v
                    project.save_meta(meta)
                    self._phase(project, "design", "approved", f"Restored before {plan.id}")
                    self._phase(project, "refinement", "approved", "Design approved")
                else:   # it was not approved before the plan: the approval the plan wrote is undone with it
                    meta.approved_versions["design"] = snap.approved_versions.get("design", 0)
                    project.save_meta(meta)
                    self._phase(project, "design", "review", f"Restored before {plan.id}; not approved")
        writer = CodeWriter(project)
        differing = {}
        for path, content in snap.files.items():
            try:
                now = writer.read(path)
            except Exception:
                continue
            if now != content:
                differing[path] = content
        code_touched = bool(differing) or project.meta().versions.get("code", 0) != snap.versions.get("code", 0)
        if not code_touched and restored:
            # Only requirements/design were written and now restored: the code and its test evidence were never
            # changed, so phases the design write marked stale return to approved if they were approved before.
            meta = project.meta()
            for phase, artefact in (("code", "code"), ("tests", "testrun")):
                approved_before = snap.approved_versions.get(phase)
                if meta.phases[phase].status == "stale" and approved_before and \
                        meta.approved_versions.get(phase) == approved_before and \
                        meta.versions.get(artefact, 0) == snap.versions.get(artefact, 0):
                    self._phase(project, phase, "approved", f"Unchanged; restored the design before {plan.id}")
        if snap.files and code_touched:                # the code is only restored (and marked for re-testing) if it changed
            for path, content in differing.items():
                if content is None:
                    try:
                        target = writer.resolve(path)
                    except Exception:
                        continue
                    if target.exists():
                        target.unlink()
                        project.remove_file(writer.project_relative(path))
                        restored.append(f"removed {path}")
                else:
                    project.write_file(writer.project_relative(path), content)
                    restored.append(path)
            old_manifest = project.version("code", snap.versions.get("code", 0), CodeManifest) if snap.versions.get("code") else None
            current = self._manifest(project)
            if old_manifest is not None and current is not None:
                # Restore only the entries of the files this plan touched: records of any other (later) change keep
                # their provenance, whether or not this plan was verified.
                entries = {f.path: f for f in old_manifest.files}
                kept = [f for f in current.files if f.path not in differing]
                restored_entries = [entries[p] for p in differing if p in entries and differing[p] is not None]
                current.files = sorted([*kept, *restored_entries], key=lambda f: f.path)
                if wrote:
                    # The plan wrote requirements/design and its files are restored: the code again implements what it
                    # implemented before the plan (provenance from the restored manifest, not from the undone plan).
                    current.design_version, current.requirements_version = old_manifest.design_version, old_manifest.requirements_version
                    current.module_map, current.known_extras = old_manifest.module_map, old_manifest.known_extras
                old_manifest = current
            if old_manifest is not None:
                v = project.write("code", old_manifest, agent="developer", summary=f"Restored the state before {plan.id}")
                restored.append(f"code manifest v{v}")
                meta = project.meta()
                was_approved = snap.approved_versions.get("code", 0) == snap.versions.get("code", 0) and snap.versions.get("code")
                meta.approved_versions["code"] = v if was_approved else snap.approved_versions.get("code", 0)
                project.save_meta(meta)
            self._mark_stale(project, ["tests", "deploy"], f"Restored the state before {plan.id}; re-run the tests")
            self._phase(project, "code", "review", f"Restored the state before {plan.id}")
            self._scan_drift(project, quiet=True)
        if self._rebase_equivalent_design(project):
            restored.append("code recorded for the restored design (same content)")
            self._scan_drift(project, quiet=True)
            self._close_continuations(project, f"restored before {plan.id}: the code implements the approved design")
        self._record_change(project, "restore", f"Restored the state before {plan.id}", artefacts=restored)
        self._move(project, plan, "restored", "developer", "Restored the previous state", ", ".join(restored) or "nothing differed")
        self._say(project, "system", f"Restored the state before **{plan.id}**: {', '.join(restored) or 'nothing differed'}.",
                  kind="notice", payload={"change_id": plan.id})


def _gates(plan: ChangePlan) -> list[dict]:
    """The approval gates of this plan and what each one makes authoritative (shown before and after approving)."""
    actions = [s.action for s in plan.steps]
    if plan.source == CONTINUATION:
        requested = "Requested the code proposal" in actions or "Kept the code as it is" in actions
        gates = [{"id": "plan", "title": "Request the code proposal",
                  "writes": f"nothing: design v{plan.design_to} is already approved; one Developer call proposes a diff for "
                            "the affected modules (or you keep the code after a structure check)",
                  "state": "approved" if requested else "rejected" if plan.status == "rejected" else
                  "pending" if plan.status == "awaiting_approval" else "not_reached"}]
        if plan.code_changes or "Approved the code diff" in actions:
            gates.append({"id": "code", "title": "Approve the code diff",
                          "writes": f"{len(plan.code_changes)} file(s) through the guarded writer"
                                    + (f", then a new test file for {', '.join(plan.tests_to_write)} (one Tester call)"
                                       if plan.tests_to_write else "") + ", then the tests run",
                          "state": "approved" if "Approved the code diff" in actions else "rejected"
                          if plan.status == "rejected" else "pending" if plan.status == "awaiting_code_approval"
                          else "not_reached"})
        authoritative = [] if plan.status == "restored" else [f"design v{plan.design_to} (approved in Architecture)",
                                                                *plan.applied]
        return [*gates, {"id": "authoritative", "title": "Authoritative now", "writes": ", ".join(authoritative),
                         "state": "info"}]
    two_step = plan.kind in ("requirement", "design")
    gates = []
    if plan.kind not in ("edit", "bug") or not plan.code_changes or "Approved the plan" in actions:
        writes = ("new approved versions of the requirements and the design (the code is proposed as a diff afterwards)"
                  if two_step else "the resolution you pick" if plan.kind == "code" else
                  "the new test files" if plan.kind == "tests" else "the proposed files")
        done = "Approved the plan" in actions
        gates.append({"id": "plan", "title": "Approve the plan", "writes": writes,
                      "state": "approved" if done else "rejected" if plan.status == "rejected" else
                      "pending" if plan.status == "awaiting_approval" else "not_reached"})
    if plan.code_changes or "Approved the code diff" in actions or plan.kind in ("edit", "bug"):
        done = "Approved the code diff" in actions
        gates.append({"id": "code", "title": "Approve the code diff",
                      "writes": f"{len(plan.code_changes)} file(s) through the guarded writer, then the tests run",
                      "state": "approved" if done else "rejected" if plan.status == "rejected" else
                      "pending" if plan.status == "awaiting_code_approval" else "not_reached"})
    authoritative = [] if plan.status == "restored" else list(plan.applied)
    return [*gates, {"id": "authoritative", "title": "Authoritative now", "writes": ", ".join(authoritative) or "nothing",
                     "state": "info"}]


def intent_note(intent, kind: str) -> str:
    """Why the plan has its kind, in one sentence (shown in the Change Studio)."""
    if intent.kind == kind:
        return f"Suggested by Wingman: the request {intent.reason}."
    return f"Chosen by you. Wingman's suggestion was “{intent.kind}”: the request {intent.reason}."


def _diff_line(diff: dict[str, list[str]]) -> str:
    return "; ".join(f"{k} {', '.join(v)}" for k, v in diff.items() if v)


def _design_refs(diff: dict[str, list[str]]) -> set[str]:
    return {ref for kind in ("added", "changed", "removed") for ref in diff.get(kind, [])}

