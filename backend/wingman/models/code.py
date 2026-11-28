"""P4-P7 artefacts: generated code, test runs, deployment checks and drift reports.

Generated source lives as plain files in `<project>/app/`. These models are the
*records about* those files: what each file implements, who wrote it, and the
hash that detects later edits.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

FileKind = Literal["source", "test", "config", "deploy", "doc"]
Origin = Literal["developer", "tester", "devops", "maintainer", "developer-edit"]


# --- what the LLM agents return -------------------------------------------------------------

class GeneratedFile(BaseModel):
    path: str = Field(description='Path relative to the project root, e.g. "taskflow/models.py".')
    content: str = Field(description="The complete file content.")
    elements: list[str] = Field(
        description='Design elements implemented here, e.g. "class:Task", "component:Task API". Empty for config/doc files.')


class Deviation(BaseModel):
    element: str = Field(description='Design element id the deviation concerns, e.g. "class:Task" or "Task.complete".')
    severity: Literal["error", "warning", "info"]
    message: str = Field(description="How the code differs from the design and why.")


class ModuleOutput(BaseModel):
    files: list[GeneratedFile]
    deviations: list[Deviation] = Field(
        description="Every place where the code could NOT follow the design exactly. Empty when it follows it.")


class TestFile(BaseModel):
    path: str = Field(description='Path relative to the project root, under "tests/".')
    content: str = Field(description="The complete pytest module.")


class TestSuite(BaseModel):
    files: list[TestFile]
    notes: str = Field(description="Assumptions the tests make about the application, one or two sentences.")


class DeploymentSpec(BaseModel):
    entrypoint: str = Field(description='ASGI/WSGI target "package.module:app", or a module run with python -m.')
    kind: Literal["asgi", "wsgi", "cli"] = Field(description=(
        '"asgi" for ASGI web apps (FastAPI, Starlette, Quart; served with uvicorn), "wsgi" for WSGI web apps (Flask, '
        'Bottle, Django WSGI; served with gunicorn), "cli" for command-line tools.'))
    port: int = Field(description="Port the service listens on; 0 for CLI tools.")
    health_path: str = Field(description='HTTP path that returns 200 when the service is up, e.g. "/health"; empty for CLI.')
    env_vars: list[str] = Field(description="Environment variable names the application reads.")
    env_defaults: list[str] = Field(description='Container defaults as NAME=value, e.g. "APP_DB=/data/app.db", so that persistent files land in data_dir.')
    data_dir: str = Field(description='Container directory for persistent data (e.g. SQLite files), "" if none.')
    smoke_command: str = Field(description="For CLI tools: a command line (after the entry module) that must exit 0; else empty.")


DiagnosisClass = Literal["code_defect", "test_defect", "requirement_ambiguity", "environment", "design_inconsistency",
                         "collection_error", "multiple_causes", "insufficient_evidence"]


class DiagnosedCause(BaseModel):
    classification: DiagnosisClass
    tests: list[str] = Field(default_factory=list, description="Test names or ids this cause explains.")
    expected: str = Field(default="", description="What the test expected.")
    actual: str = Field(default="", description="What the application actually did (from the evidence).")
    requirement_says: str = Field(default="", description="What the requirement / acceptance criterion actually says.")
    reasoning: str = Field(default="", description="Why this is a code defect, a test defect or an ambiguity.")
    confidence: Literal["high", "medium", "low"] = "medium"


class CodeEdit(BaseModel):
    """One targeted change: replace an exact, unique excerpt of an existing file. Wingman applies it deterministically
    (no AI) and refuses it when the excerpt is not found exactly once, so an edit can never rewrite unrelated code."""

    path: str = Field(description="Existing file, relative to the application root (as shown in the source excerpts).")
    find: str = Field(description="Exact text currently in the file, copied verbatim with its indentation, long enough "
                                  "to occur only once (usually the whole function or the lines around the change).")
    replace: str = Field(description="The new text for exactly that excerpt.")


class Diagnosis(BaseModel):
    classification: DiagnosisClass
    explanation: str = Field(description="What went wrong and why, citing test names and file paths.")
    suspect_files: list[str]
    fix_summary: str = Field(description="What the proposed change does.")
    edits: list[CodeEdit] = Field(default_factory=list, description=(
        "The fix as targeted edits of existing files (preferred). Change only the function or test that is wrong."))
    files: list[GeneratedFile] = Field(default_factory=list, description=(
        "Complete content only for a NEW file. Never use this to rewrite an existing file; use edits."))
    confidence: Literal["high", "medium", "low"] = "medium"
    # One entry per independent cause; several entries only when the evidence shows different causes.
    causes: list[DiagnosedCause] = Field(default_factory=list)


# --- stored artefacts -------------------------------------------------------------------------

class CodeFile(BaseModel):
    path: str
    kind: FileKind
    layer: str = ""
    sha256: str
    elements: list[str] = []
    requirement_ids: list[str] = []
    origin: Origin = "developer"
    generation: int = 1


class SmokeCheck(BaseModel):
    """Does the generated application start at all? One short, sandboxed start (tools/smoke.py)."""

    status: Literal["passed", "failed", "environment", "inconclusive", "not_checked"] = "not_checked"
    kind: str = ""               # cli | asgi | unsupported
    command: str = ""            # what was run, for the record (argv joined; never run through a shell)
    category: str = ""           # application | dependency | timeout | sandbox | unsupported
    detail: str = ""
    runner: str = ""             # docker | local-unsandboxed | unavailable
    code_version: int = 0
    checked_at: float = 0.0


class CodeManifest(BaseModel):
    """Artefact "code": every generated file with its provenance, plus deviations from the design."""

    files: list[CodeFile] = []
    deviations: list[Deviation] = []
    module_map: dict[str, str] = {}          # class name -> file path
    known_extras: list[str] = []             # supporting symbols accepted at generation time (DTOs, errors)
    change_tests: list[str] = []             # test files written by Change Studio changes (kept on suite regeneration)
    entrypoint: str = ""
    design_version: int = 0
    requirements_version: int = 0
    conflicts: list[str] = []                # files not written because they were edited by hand
    # Files a full regeneration kept because they hold an accepted repair (origin "tester"); replaced only on request.
    preserved: list[str] = []
    smoke: SmokeCheck | None = None


class TestCaseResult(BaseModel):
    __test__ = False  # not a pytest class

    id: str
    name: str
    outcome: Literal["passed", "failed", "error", "skipped"]
    duration: float = 0.0
    message: str = ""
    traceback: str = ""
    requirement_ids: list[str] = []
    file: str = ""
    output: str = ""                     # captured stdout/stderr of the test (junit system-out/-err), shortened


def is_collection_error(case: "TestCaseResult") -> bool:
    """pytest reports a module it could not import as ONE error entry (no test name inside the module): it stands for
    an unknown number of tests that never ran, not for one failed test."""
    message = case.message.strip().lower()
    return case.outcome == "error" and (message.startswith("collection failure") or message.startswith("error collecting"))


class TestReport(BaseModel):
    __test__ = False  # not a pytest class

    runner: Literal["docker", "local-unsandboxed", "unavailable"]
    ok: bool = False
    started_at: float = 0.0
    duration: float = 0.0
    cases: list[TestCaseResult] = []
    coverage: dict[str, dict[str, int]] = {}   # REQ id -> {"tests": n, "passed": n}
    uncovered: list[str] = []                  # functional requirements without any test
    error: str = ""                            # why nothing ran (sandbox unavailable, timeout, ...)
    output_tail: str = ""
    code_version: int = 0
    attempt: int = 1
    # Content the run was produced on (tools/evidence.py): semantic hash per file the tests depend on, and the raw
    # hash, so a later version can be compared by content (deployment-only or comment-only changes keep it valid).
    fingerprint: dict[str, str] = {}
    raw: dict[str, str] = {}
    image: str = ""                       # the test environment (image) the run used; "" when not recorded

    @property
    def counts(self) -> dict[str, int]:
        result = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
        for case in self.cases:
            result[case.outcome] += 1
        return result


class DeployCheck(BaseModel):
    name: str
    status: Literal["passed", "failed", "unavailable", "skipped"]
    detail: str = ""


class DeployReport(BaseModel):
    spec: DeploymentSpec | None = None
    files: list[str] = []
    checks: list[DeployCheck] = []
    commands: list[str] = []
    verified: bool = False       # True only when the container was built, started and answered
    code_version: int = 0        # the code version these files and checks belong to
    validated: bool = False      # a real build-and-start was attempted (False: only static checks so far)
    validated_at: float = 0.0
    outcome: str = ""            # one line: "Image built. Application startup failed."
    raw: dict[str, str] = {}     # content hash of every file at validation (deployment evidence is stale on ANY change)
    diagnosis: dict | None = None    # tools/deploy_diagnosis.DeployDiagnosis, with an optional repair proposal
    repair_history: list[dict] = []  # applied repairs: id, title, files, ts


class DriftItem(BaseModel):
    id: str
    kind: Literal["missing_class", "extra_class", "missing_method", "extra_method", "signature_changed",
                  "base_changed", "enum_changed", "file_edited", "syntax_error"]
    element: str
    path: str = ""
    severity: Literal["error", "warning", "info"] = "warning"
    detail: str
    design: str = ""     # what the design says
    code: str = ""       # what the code says


class DriftReport(BaseModel):
    items: list[DriftItem] = []
    edited_files: list[str] = []
    scanned_at: float = 0.0
    design_version: int = 0
    code_version: int = 0        # code version the scan compared (0: recorded before this was tracked = unknown)
    note: str = ("Structural comparison only (classes, methods, parameters, bases). Behaviour inside method "
                 "bodies is not compared; passing tests are the evidence for behaviour.")

    @property
    def structural(self) -> list[DriftItem]:
        return [i for i in self.items if i.kind not in ("file_edited",)]


class Proposal(BaseModel):
    """A change Wingman wants to make to the generated files. Nothing is written until the developer applies it."""

    id: str
    kind: Literal["test_fix", "sync_code", "change"]
    summary: str
    explanation: str = ""
    classification: str = ""
    files: dict[str, str] = {}        # path -> complete new content
    diffs: dict[str, str] = {}        # path -> unified diff against the file on disk
    deviations: list[Deviation] = []
    created_at: float = 0.0
    applied: bool = False
    group_keys: list[str] = []        # failure root causes this proposal was made for (no repeat for the same causes)
    code_version: int = 0
    # --- repair safety (test fixes): what the proposal was made against and what validating it showed
    base_hashes: dict[str, str] = {}  # path -> sha256 of the file the diff was computed against (re-checked on apply)
    scope: Literal["", "code", "tests", "mixed"] = ""   # which kind of files the change touches
    dropped: list[str] = []           # files the model changed outside the diagnosis' scope (not applied, said so)
    causes: list[DiagnosedCause] = []
    confidence: str = ""
    # Why no (or only part of a) file change is proposed, deterministic (tools/repair_validation.diagnosis_scope).
    note: str = ""
    # Failure groups of this diagnosis the proposal does not address: each can be diagnosed on its own.
    open_groups: list[str] = []
    session_id: str = ""               # the "fix failing tests" session that produced it ("" = a single diagnosis)
    strategy: str = ""                 # how the candidate was produced (first attempt, narrower retry, decision)
    rejected_reason: str = ""          # why Wingman (unsafe validation) or the developer rejected it
    validation: "RepairValidation | None" = None
    status: Literal["proposed", "validating", "validated", "applied", "rejected", "superseded"] = "proposed"
    override_reason: str = ""          # an explicit, recorded decision to apply although validation did not pass
    applied_at: float = 0.0
    applied_code_version: int = 0
    applied_hashes: dict[str, str] = {}   # path -> sha256 right after applying (restore checks against it)
    before: dict[str, str] = {}           # path -> content before applying (restore source)
    restored: bool = False


class ValidationIssue(BaseModel):
    kind: Literal["syntax", "removed_symbol", "removed_test", "weakened_test", "scope", "stale_base", "unsafe_path",
                  "incomplete"]
    path: str = ""
    symbol: str = ""
    detail: str
    blocking: bool = True


class TestDelta(BaseModel):
    __test__ = False
    fixed: list[str] = []             # failing in the baseline, passing in the candidate
    regressed: list[str] = []         # passing in the baseline, failing/error in the candidate
    still_failing: list[str] = []
    newly_skipped: list[str] = []     # passing in the baseline, skipped in the candidate
    missing: list[str] = []           # in the baseline, absent from the candidate run (removed, renamed or not collected)
    added: list[str] = []             # only in the candidate run (new tests)


class RepairValidation(BaseModel):
    """Evidence from running a proposed repair on an isolated copy of the application (the project is untouched)."""

    outcome: Literal["improvement", "no_improvement", "regression", "collection_failed", "blocked", "not_comparable"]
    summary: str
    runner: str = ""
    ran_at: float = 0.0
    duration: float = 0.0
    base_code_version: int = 0
    base_fingerprint: dict[str, str] = {}      # sources the candidate was built on (sha per file)
    candidate_hashes: dict[str, str] = {}      # sha of every file the candidate changed
    baseline_run_version: int = 0              # testrun artefact version used as baseline (0: none comparable)
    baseline_counts: dict[str, int] = {}
    candidate_counts: dict[str, int] = {}
    baseline_collected: int = 0
    candidate_collected: int = 0
    collection_errors: list[str] = []
    issues: list[ValidationIssue] = []
    delta: TestDelta = TestDelta()
    targeted_fixed: int = 0                    # tests of the diagnosed groups that now pass
    targeted_total: int = 0
    output_tail: str = ""

    @property
    def safe(self) -> bool:
        return self.outcome == "improvement"


Proposal.model_rebuild()


# --- "Fix failing tests with AI": one bounded, recorded repair session --------------------------------------------------

RepairStepName = Literal["analyzing", "investigating", "generating", "validating", "regression_retry",
                         "awaiting_approval", "running_tests", "completed", "partial", "blocked", "stopped"]


class RepairAttempt(BaseModel):
    """One diagnosis + candidate for one failure group, and what became of it (never the model's private reasoning)."""

    strategy: str                                  # first | narrower | decision:code | decision:tests
    classification: str = ""
    scope: str = ""                                # code | tests | ""
    files: list[str] = []
    outcome: str = ""                              # improvement | regression | no_improvement | invalid_candidate |
                                                   # repeated_candidate | no_fix | needs_decision | blocked | ...
    summary: str = ""
    regressed: list[str] = []                      # previously passing tests that failed with the candidate
    fixed: list[str] = []
    proposal_id: str = ""
    candidate_hash: str = ""


class GroupRepair(BaseModel):
    key: str
    title: str
    category: str = ""
    tests: list[str] = []
    # pending | working | awaiting_approval | applied | resolved | unresolved | needs_decision | blocked | rejected
    status: str = "pending"
    reason: str = ""                               # why it is unresolved / blocked / needs a decision
    question: str = ""                             # the focused decision the developer is asked (ambiguity)
    attempts: list[RepairAttempt] = []


class RepairLogEntry(BaseModel):
    ts: float
    step: RepairStepName
    group: str = ""
    detail: str = ""


class RepairSession(BaseModel):
    """Working state of one "fix failing tests" run (tests/repair_session.json). Every candidate is validated on an
    isolated copy; only validated improvements reach the developer, and nothing is applied without their approval."""

    id: str
    status: Literal["running", "awaiting_approval", "completed", "partial", "blocked", "stopped"] = "running"
    step: RepairStepName = "analyzing"
    detail: str = ""
    started_at: float = 0.0
    updated_at: float = 0.0
    code_version: int = 0                          # the code the session currently works on
    only_groups: list[str] = []                    # "Fix this group": the session is limited to these groups
    before: dict[str, int] = {}                    # passed / failed counts when the session started
    after: dict[str, int] = {}                     # counts of the latest real run
    groups: list[GroupRepair] = []
    diagnoses: int = 0                             # AI diagnoses used (bounded)
    applied: int = 0                               # validated repairs the developer applied
    pending_proposal: str = ""
    log: list[RepairLogEntry] = []
    blockers: list[str] = []                       # what is left and why, in words
