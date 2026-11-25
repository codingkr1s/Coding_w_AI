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
    kind: Literal["asgi", "cli"]
    port: int = Field(description="Port the service listens on; 0 for CLI tools.")
    health_path: str = Field(description='HTTP path that returns 200 when the service is up, e.g. "/health"; empty for CLI.')
    env_vars: list[str] = Field(description="Environment variable names the application reads.")
    env_defaults: list[str] = Field(description='Container defaults as NAME=value, e.g. "APP_DB=/data/app.db", so that persistent files land in data_dir.')
    data_dir: str = Field(description='Container directory for persistent data (e.g. SQLite files), "" if none.')
    smoke_command: str = Field(description="For CLI tools: a command line (after the entry module) that must exit 0; else empty.")


class Diagnosis(BaseModel):
    classification: Literal["code_defect", "test_defect", "environment", "design_inconsistency"]
    explanation: str = Field(description="What went wrong and why, citing test names and file paths.")
    suspect_files: list[str]
    fix_summary: str = Field(description="What the proposed change does.")
    files: list[GeneratedFile] = Field(description="Complete replacement content for every file the fix touches.")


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
