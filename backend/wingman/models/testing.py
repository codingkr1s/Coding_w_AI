"""P5 read models: dependency preflight, failure root-cause groups and requirement verification states.

They are derived deterministically from stored artefacts (the test report, the generated sources and the manifest of
declared dependencies) plus a probe of the sandbox image. Nothing here is produced by a model.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

IssueKind = Literal[
    "not_installed",        # declared in requirements.txt, imported, missing in the test environment
    "not_declared",         # imported third-party module that no declared dependency provides
    "unresolved",           # imported module whose distribution cannot be determined (reported, never guessed)
    "invalid_requirement",  # a requirements.txt line Wingman will not install (URL, path, option, bad syntax)
    "missing_entrypoint",   # the manifest names an entry point that does not exist
    "sandbox_unavailable",  # the environment could not be inspected
]


class PreflightIssue(BaseModel):
    kind: IssueKind
    severity: Literal["blocking", "warning", "info"]
    module: str = ""                 # import name, e.g. "jinja2"
    distribution: str = ""           # distribution that provides it, when known, e.g. "jinja2" / "python-multipart"
    files: list[str] = []            # where it is imported
    detail: str = ""


class PreflightReport(BaseModel):
    checked_at: float = 0.0
    image: str = ""                  # the sandbox image the tests would run in
    environment: Literal["base", "project", "unknown"] = "unknown"
    python: str = ""
    declared: list[str] = []         # validated requirement strings from requirements.txt
    third_party: dict[str, list[str]] = {}   # imported third-party module -> files
    issues: list[PreflightIssue] = []
    installable: list[str] = []      # declared requirements a project environment would install
    ok: bool = False                 # no blocking issue

    @property
    def blocking(self) -> list[PreflightIssue]:
        return [i for i in self.issues if i.severity == "blocking"]


Category = Literal["environment", "infrastructure", "application", "assertion", "test_quality", "unknown"]


class FailureGroup(BaseModel):
    key: str                         # stable fingerprint, e.g. "missing-module:jinja2"
    category: Category
    title: str
    explanation: str
    confidence: Literal["high", "medium", "low"]
    evidence: list[str] = []         # the facts the classification rests on
    test_ids: list[str] = []
    phases: dict[str, int] = {}      # setup / call / collection -> count
    representative: str = ""         # id of the test whose traceback is shown
    traceback: str = ""
    files: list[str] = []            # application/test files on the failing path
    requirement_ids: list[str] = []
    remediation: str = ""
    action: Literal["", "prepare_environment", "declare_dependency", "diagnose_code", "review_tests", "open_code"] = ""
    ai_needed: bool = False
    changes_files: bool = False
    needs_approval: bool = False
    # How sure the classification is, in words the UI shows (never stronger than the evidence):
    #   confirmed  the evidence identifies the cause (missing module, the raising application frame)
    #   likely     strong evidence, one interpretation remains (an assertion in the test body)
    #   possible   plausible from the exception alone; the test or the application may be at fault
    #   unclear    no usable evidence
    certainty: Literal["confirmed", "likely", "possible", "unclear"] = "unclear"
    # Is this one cause shared by several tests?
    #   shared     several tests, same deterministic evidence (same missing module, same raising frame + exception)
    #   probable   several tests with the same normalised exception text only (no common application frame)
    #   individual one test
    sharing: Literal["shared", "probable", "individual"] = "individual"
    # Where to look, by role (only paths that exist in the project are marked exists=True; nothing is guessed):
    #   observed        where the failure surfaced (the test module pytest could not import, the failing test)
    #   expected_source the module that should provide a missing symbol / the project module that is missing
    #   raising         the application frame that raised
    locations: list[dict] = []
    # Deterministic observations that question the test itself (never a verdict): e.g. the asserted text is in the
    # output, but on another line than the one the test checks.
    hints: list[str] = []


RequirementState = Literal["verified", "failing", "blocked_environment", "blocked_infrastructure", "not_run",
                           "unverified", "stale"]


class TestAnalysis(BaseModel):
    __test__ = False

    summary: dict[str, int] = {}     # passed, failed_assertions, errors, skipped, could_not_run, groups, total
    groups: list[FailureGroup] = []
    requirements: dict[str, RequirementState] = {}
    headline: str = ""
    stale: bool = False
    currency: dict = {}               # tools/evidence.Currency: why the run is current, reused or stale
