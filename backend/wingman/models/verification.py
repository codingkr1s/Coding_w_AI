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
    outcome: Literal["killed", "survived", "timeout", "error"] = "error"
    killed_by: list[str] = []        # failing test ids
    requirement_ids: list[str] = []  # requirements of the tests that caught it
    seconds: float = 0.0
    detail: str = ""


class MutationReport(BaseModel):
    ran_at: float = 0.0
    code_version: int = 0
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
        return sum(m.outcome == "survived" for m in self.mutants)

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
