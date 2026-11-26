"""Verification evidence beyond "the tests pass": mutation testing and architecture fitness checks.

Every number here comes from an execution that actually happened; when something was not run it is reported as
"not_run", never as a pass.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, model_validator

# killed:       a test that actually ran failed (assertion or exception in a test) with the mutant in place
# survived:     the tests ran and all passed with the mutant in place
# timeout:      the run exceeded its time limit; detection is NOT confirmed
# error:        infrastructure, Docker, collection or runner errors prevented a valid result
# inconclusive: the run finished but its evidence does not support either verdict (no results, contradictory exit)
# invalid:      the mutant could not be built (site gone, does not compile); never executed, not "attempted"
MutantOutcome = Literal["killed", "survived", "timeout", "error", "inconclusive", "invalid"]
UNRESOLVED = ("timeout", "error", "inconclusive")


class Mutant(BaseModel):
    id: str
    file: str
    line: int
    operator: str                    # e.g. "raise -> pass", "== -> !="
    original: str
    mutated: str
    outcome: MutantOutcome = "error"
    # what the outcome rests on: test_failure | test_error | collection | runner | timeout | no_results | report |
    # contradictory | not_built | legacy ("" on reports written before this field existed)
    evidence: str = ""
    exit_code: int | None = None     # the test runner's exit code (None: not executed or not recorded)
    tests_run: int = 0               # test cases in the run's report (passed + failed + errored, not skipped)
    killed_by: list[str] = []        # failing test ids
    requirement_ids: list[str] = []  # requirements of the tests that caught it
    seconds: float = 0.0
    detail: str = ""
    function: str = ""               # enclosing "Class.method" or function, "" at module level
    affects: list[str] = []          # requirements the mutated code serves (from the design's requirement ids)
    hint: str = ""                   # for survivors: why it may have survived (not exercised / not asserted)
    verdict: Literal["", "equivalent", "gap"] = ""   # the developer's review of a survivor
    verdict_reason: str = ""

    @model_validator(mode="after")
    def _reinterpret_legacy(self) -> "Mutant":
        """Reports written before the outcome model was corrected stay readable and are shown honestly: a timeout was
        stored with "(counts as caught)", and an import failure without a failing test was stored as "killed"."""
        if self.evidence:
            return self
        if self.outcome == "timeout":
            self.evidence = "timeout"
            self.detail = "Execution exceeded its time limit. Test detection could not be confirmed. (older run)"
        elif self.outcome == "killed" and not self.killed_by and "could not even import" in self.detail:
            self.outcome, self.evidence = "error", "collection"
            self.detail = ("The tests could not import the mutated code; no test ran, so detection is not confirmed. "
                           "(older run)")
        return self


class MutationReport(BaseModel):
    ran_at: float = 0.0
    code_version: int = 0
    fingerprint: dict[str, str] = {}
    raw: dict[str, str] = {}
    runner: str = ""
    candidates: int = 0              # mutation sites found
    mutants: list[Mutant] = []
    limit: int = 0
    sampled: int = 0                 # mutants selected for this run (0 on older reports: then len(mutants))
    complete: bool = True            # False while running, and if the run was interrupted (partial results)
    interrupted: str = ""            # why it stopped early ("" if it completed, or if the process died)
    timeout_s: float = 0.0
    error: str = ""
    note: str = ("Bounded mutation testing: a small sample of realistic defects. The score counts only mutants a test "
                 "actually detected, out of those with a clear result; timeouts, errors and inconclusive runs are shown "
                 "separately and never count as detected. A sample is not a proof of correctness, and a survivor can be "
                 "an equivalent mutant.")

    @property
    def killed(self) -> int:
        """Mutants a test that actually ran detected. Timeouts, errors and inconclusive runs are NOT kills."""
        return sum(m.outcome == "killed" for m in self.mutants)

    def count(self, outcome: str) -> int:
        return sum(m.outcome == outcome for m in self.mutants)

    @property
    def unresolved(self) -> int:
        return sum(m.outcome in UNRESOLVED for m in self.mutants)

    @property
    def attempted(self) -> int:
        """Mutants that were executed: killed + survived (incl. equivalent) + timeout + error + inconclusive."""
        return sum(m.outcome != "invalid" for m in self.mutants)

    def summary(self) -> dict:
        """Every count the UI, the Assistant and the outcome texts use, from one place."""
        return {"killed": self.killed, "survived": self.survived, "equivalent": self.equivalent,
                "timeouts": self.count("timeout"), "errors": self.count("error"),
                "inconclusive": self.count("inconclusive"), "invalid": self.count("invalid"),
                "unresolved": self.unresolved, "evaluated": self.killed + self.survived, "attempted": self.attempted,
                "sampled": self.sampled or len(self.mutants), "candidates": self.candidates,
                "complete": self.complete, "interrupted": self.interrupted, "score": self.score,
                "formula": "killed / (killed + survived); equivalent survivors, timeouts, errors, inconclusive and "
                           "invalid mutants are excluded"}

    def headline(self) -> str:
        """One honest sentence: never 'all detected' while any attempted mutant is unresolved."""
        s = self.summary()
        if not s["attempted"]:
            return "No mutant could be executed; test strength is not measured."
        text = f"{s['killed']} of {s['attempted']} attempted mutants were detected by a failing test"
        text += f", {s['survived']} survived" if s["survived"] else ""
        if s["unresolved"]:
            parts = [f"{s[k]} {label}" for k, label in (("timeouts", "timed out"), ("errors", "errored"),
                                                         ("inconclusive", "inconclusive")) if s[k]]
            text += f"; {', '.join(parts)} (not counted as detected)"
        text += "." if s["score"] is None else f". Score {s['score']:.0%} of {s['evaluated']} evaluated."
        if not s["complete"]:
            text += f" Partial run: {len(self.mutants)} of {s['sampled']} sampled mutants have a result."
        return text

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
