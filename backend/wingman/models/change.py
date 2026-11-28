"""P7 artefact: a ChangePlan, the single record of one change from request to verified result.

A change has a kind (requirement / design / code / bug), moves through an explicit state machine (ALLOWED), and keeps
everything the developer needs to decide and to undo it: what was asked, what Wingman understood, the proposed
requirement/design/code changes with their diffs, the deterministic impact, review findings, the verification result,
a timeline of steps (which agent or tool did what), and a snapshot of the state before anything was applied.

Plans are stored as maintenance/changes/CH-<n>.json. They never hold project state of their own: applying a plan
writes through the normal artefact paths (versioned requirements and design, guarded code writer, test runner).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

from .design import DesignModel
from .requirements import RequirementsDoc

ChangeKind = Literal["requirement", "design", "code", "bug", "tests", "edit"]

ChangeStatus = Literal[
    "draft",                   # recorded, not analysed yet
    "analyzing",               # agents/tools are working out impact and proposals
    "awaiting_approval",       # plan ready: requirement/design proposal (or resolution options) await the developer
    "applying",                # approved; artefacts are being written
    "awaiting_code_approval",  # targeted code change (diff) awaits the developer
    "verifying",               # tests and checks run against the new versions
    "completed",               # applied and verified (or nothing needed verifying)
    "verification_failed",     # applied, but tests fail or structural differences remain
    "failed",                  # an operation failed; `partial` says whether anything was written
    "blocked",                 # a precondition is missing (no code, no tests, file not found); retrying cannot help
    "rejected",                # the developer declined; nothing was applied by the rejected step
    "conflict",                # an artefact changed since the plan was made; nothing was applied
    "restored",                # the pre-change state was restored
]

# Explicit transitions. A change does not have to visit every state (a design-only change of a project without code
# skips the code steps; a bug fix starts at the code proposal).
ALLOWED: dict[str, set[str]] = {
    "draft": {"analyzing", "rejected"},
    "analyzing": {"awaiting_approval", "awaiting_code_approval", "failed", "verification_failed", "blocked"},
    "awaiting_approval": {"applying", "rejected", "conflict", "analyzing"},
    "applying": {"awaiting_code_approval", "verifying", "completed", "failed"},
    # verification_failed: a REPAIR diff (the change is already applied and verified as failing) was rejected
    "awaiting_code_approval": {"applying", "rejected", "conflict", "analyzing", "verification_failed"},
    "verifying": {"completed", "verification_failed", "failed"},
    "verification_failed": {"analyzing", "restored", "completed"},
    "completed": {"restored"},
    "failed": {"analyzing", "restored", "rejected"},
    "blocked": {"analyzing", "rejected"},
    "rejected": {"analyzing", "restored"},       # restored: a code diff rejected after the plan gate wrote artefacts
    "conflict": {"analyzing", "restored"},       # restored: the plan gate had written artefacts before the conflict
    "restored": set(),
}

TERMINAL = {"completed", "rejected", "restored"}


class ChangeStep(BaseModel):
    """One entry of the timeline: who did what. Agents' private reasoning is never recorded, only observable actions."""

    ts: float
    actor: str                       # agent key ("analyst", "architect", ...), "tool:<name>" or "developer"
    action: str
    detail: str = ""
    status: Literal["ok", "warning", "failed", "info"] = "ok"


class ImpactItem(BaseModel):
    id: str
    type: str
    label: str
    relation: Literal["confirmed", "direct", "inferred"]
    reason: str = ""


class CodeChange(BaseModel):
    path: str
    content: str
    diff: str
    hand_edited: bool = False        # applying overwrites edits the developer made by hand (shown before approval)
    new_file: bool = False
    base_sha: str = ""               # hash of the file the diff was computed against (re-checked before writing)
    # tools/change_scope.categorize: behaviour | structure | metadata | comments | tests | config | docs
    category: str = ""
    summary: str = ""
    flags: list[str] = []


class Verification(BaseModel):
    """What was actually executed after the change. Structural and behavioural evidence are kept apart."""

    ran_at: float = 0.0
    code_version: int = 0
    tests_ran: bool = False
    runner: str = ""
    passed: int = 0
    failed: int = 0
    errors: int = 0
    failing_tests: list[str] = []
    # Failing tests that already failed in the last test run before the change (not caused by it). Only the others
    # count against the change.
    preexisting_failures: list[str] = []
    affected_requirements: dict[str, str] = {}    # REQ id -> verified | failing | unverified
    structural_differences: int = 0                # drift items (error/warning) after the change
    deployment: str = "not_applicable"             # validated | failed | unavailable | not_applicable
    files_checked: list[str] = []                  # edited files re-read after the write: they hold the approved text
    files_mismatch: list[str] = []                 # edited files whose content on disk differs from the approved diff
    note: str = ""
    # Where the behavioural evidence comes from: "executed" (the tests ran after the change), "reused" (not re-run: the
    # previous run is still valid by content, tools/evidence.py), "not_run" (no tests exist or none could run).
    evidence: str = ""
    evidence_note: str = ""
    # New public behaviour the change added (Class.method or function, from the syntax trees before and after) and the
    # part of it no test refers to. Passing regression tests do not evidence behaviour nothing tests.
    new_symbols: list[str] = []
    untested_symbols: list[str] = []
    # Start check of the changed application (tools/smoke.py): passed | failed | environment | not_checked | ""
    smoke: str = ""
    smoke_detail: str = ""
    # User-visible changes: "updated" (a file that renders the page changed), "unchanged" (none did: the change cannot
    # be visible), "not_found" (Wingman found no file that renders a page), "" (not a user-visible change).
    ui_check: str = ""
    ui_files_changed: list[str] = []


class Snapshot(BaseModel):
    """The state before the plan was applied, enough to restore it."""

    versions: dict[str, int] = {}
    approved_versions: dict[str, int] = {}
    files: dict[str, str | None] = {}  # path -> content before (None = the file did not exist)
    taken_at: float = 0.0


class ChangePlan(BaseModel):
    id: str
    project_id: str
    kind: ChangeKind
    status: ChangeStatus = "draft"
    request: str
    created_at: float
    updated_at: float
    base_versions: dict[str, int] = {}          # artefact versions the analysis was based on (optimistic locking)

    understanding: str = ""                     # what Wingman understood (agent summary, or deterministic for code)
    requirements_diff: dict[str, list[str]] = {}
    proposed_requirements: RequirementsDoc | None = None
    design_diff: dict[str, list[str]] = {}
    unexpected_changes: dict[str, list[str]] = {}
    proposed_design: DesignModel | None = None
    impact: list[ImpactItem] = []
    affected_files: list[str] = []
    affected_classes: list[str] = []
    tests_to_run: list[str] = []                # test node ids linked to the affected requirements
    tests_to_write: list[str] = []              # functional requirements that have no test yet
    findings: list[dict[str, Any]] = []         # review findings on the proposal (rule-based unless stated)
    risks: list[str] = []
    resolution_options: list[str] = []         # for code-driven changes: code_to_design | design_to_code | defer
    resolution: str = ""

    code_changes: list[CodeChange] = []
    # What the code gate actually wrote, per file (a repair diff replaces code_changes; the restore and the
    # "changed since applied" check need what is on disk because of this plan).
    written_changes: list[CodeChange] = []
    # Tests that failed before the plan's first write (the baseline every later verification compares with).
    baseline_failures: list[str] | None = None
    tests_written: bool = False                 # the targeted tests for tests_to_write exist (not rewritten by a repair)
    code_base_version: int = 0
    code_note: str = ""

    verification: Verification | None = None
    repair_rounds: int = 0
    steps: list[ChangeStep] = []
    snapshot: Snapshot | None = None
    applied: list[str] = []                     # artefacts written by this plan, in order
    partial: bool = False                       # some but not all artefacts were written before a failure
    error: str = ""
    llm_calls: int = 0
    llm_cached: int = 0
    source: str = "studio"                      # studio | chat | maintenance | design_approval
    # source "design_approval": the continuation of a design version approved outside the Change Studio. The design is
    # already authoritative; the plan only carries the code from `design_from` (what the code was built from) to
    # `design_to` (the approved design). Its first gate requests a code proposal; nothing is written before the diff gate.
    design_from: int = 0
    design_to: int = 0
    # The design version the code diff was proposed against: a diff is never applied to a different design.
    code_design_version: int = 0

    # Why the plan cannot continue, when a precondition is missing (status "blocked"): missing_file | ambiguous_file |
    # choose_file | no_code | no_tests | no_design | no_requirements | unsupported_file. The UI offers recovery actions
    # for the code instead of a generic retry.
    blocker: str = ""
    candidates: list[str] = []                  # existing files to pick from (missing or ambiguous file)
    intent_reason: str = ""                     # why this kind was chosen (deterministic, shown to the developer)
    file_hint: str = ""                         # a file the developer picked after a blocked analysis
    edit_mode: str = ""                         # edit plans: "deterministic" (no AI) | "ai"
    # A change the user should see (tools/ui_surface.py): the files that render the page. They are part of the code
    # proposal, and verification checks that the approved diff actually changed one of them.
    user_visible: bool = False
    ui_files: list[str] = []

    def can_move_to(self, status: str) -> bool:
        return status in ALLOWED.get(self.status, set())
