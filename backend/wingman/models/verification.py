"""Verification evidence beyond "the tests pass": mutation testing and architecture fitness checks.

Every number here comes from an execution that actually happened; when something was not run it is reported as
"not_run", never as a pass.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class Mutant(BaseModel):
    id: str
    file: str
    line: int
    operator: str                    # e.g. "raise -> pass", "== -> !="
    original: str
    mutated: str
    outcome: Literal["killed", "survived", "timeout", "error", "invalid"] = "error"
    killed_by: list[str] = []        # failing test ids
    requirement_ids: list[str] = []  # requirements of the tests that caught it
    seconds: float = 0.0
    detail: str = ""
    function: str = ""               # enclosing "Class.method" or function, "" at module level
    affects: list[str] = []          # requirements the mutated code serves (from the design's requirement ids)
    hint: str = ""                   # for survivors: why it may have survived (not exercised / not asserted)
    verdict: Literal["", "equivalent", "gap"] = ""   # the developer's review of a survivor
    verdict_reason: str = ""


class MutationReport(BaseModel):
    ran_at: float = 0.0
    code_version: int = 0
    fingerprint: dict[str, str] = {}
    raw: dict[str, str] = {}
    runner: str = ""
    candidates: int = 0              # mutation sites found
    mutants: list[Mutant] = []
    limit: int = 0
    timeout_s: float = 0.0
    error: str = ""
    note: str = ("Bounded mutation testing: a sample of small, realistic defects. A high score means the tests catch "
                 "these kinds of defects; it is not a proof of correctness. A survivor can also be an equivalent mutant.")

    @property
    def killed(self) -> int:
        return sum(m.outcome in ("killed", "timeout") for m in self.mutants)

    @property
    def survived(self) -> int:
        """Survivors that count against the tests (reviewed-equivalent ones are excluded and reported separately)."""
        return sum(m.outcome == "survived" and m.verdict != "equivalent" for m in self.mutants)

    @property
    def equivalent(self) -> int:
        return sum(m.outcome == "survived" and m.verdict == "equivalent" for m in self.mutants)

    @property
    def score(self) -> float | None:
        judged = self.killed + self.survived
        return round(self.killed / judged, 3) if judged else None


class FitnessCheck(BaseModel):
    id: str
    title: str
    status: Literal["passed", "failed", "warning", "not_run"]
    detail: str = ""
    items: list[str] = []
    # What the check requires, what it is computed from, and where the developer resolves a failure.
    expected: str = ""
    basis: str = ""
    screen: str = ""
    action: str = ""


# --- test quality (deterministic analysis of the generated tests) -------------------------------------------

class CriterionCoverage(BaseModel):
    requirement_id: str
    index: int                          # 1-based position of the acceptance criterion
    text: str
    tests: list[str] = []
    mapping: Literal["marker", "inferred", "none"] = "none"   # marker = @pytest.mark.criterion; inferred = by wording
    # blocked = linked tests did not reach the behaviour (environment or test setup): no evidence either way
    status: Literal["passed", "failed", "blocked", "not_run", "stale", "no_test"] = "no_test"
    results: dict[str, str] = {}         # linked test id -> outcome in the latest run (parametrised variants merged)


class EntryPointEvidence(BaseModel):
    interface: str                      # cli | api | web
    run_command: str                    # how the application is started, e.g. "python -m taskapp"
    env_vars: list[str] = []            # environment variables the code reads
    exercised: bool = False             # some test starts the real entry point (subprocess, main(), HTTP client)
    via: list[str] = []
    exit_codes: bool = False
    output: bool = False
    error_paths: bool = False
    persistence_across_runs: bool = False
    http_status: bool = False


class QualityGap(BaseModel):
    kind: Literal["criterion_untested", "criterion_failing", "entry_point_untested", "exit_codes_untested",
                  "error_path_untested", "persistence_untested", "http_status_untested", "mutant_survived"]
    severity: Literal["high", "medium", "low"]
    detail: str
    requirement_id: str = ""
    criterion: int = 0
    location: str = ""


class TestQualityReport(BaseModel):
    __test__ = False
    criteria: list[CriterionCoverage] = []
    entry: EntryPointEvidence | None = None
    gaps: list[QualityGap] = []
    by_marker: int = 0
    inferred: int = 0
    summary: str = ""
