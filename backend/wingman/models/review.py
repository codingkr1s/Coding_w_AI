"""P3 artefact: design review findings (rule-based checks plus LLM review)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["error", "warning", "info"]


class Finding(BaseModel):
    id: str
    severity: Severity
    category: str
    message: str
    elements: list[str] = []
    suggestion: str = ""
    source: Literal["rule", "llm"] = "rule"
    # Root-cause key for rule findings (e.g. rule "undefined-actor", subject "Librarian"); empty for LLM findings and
    # for reports written before these fields existed (design_quality derives them from the message then).
    rule: str = ""
    subject: str = ""
    # Where an AI-review finding stands. Rule findings are re-checked after every change and simply disappear when
    # resolved; AI findings are only re-checked by a new AI review, so their state is recorded:
    #   open      reported, not worked on (status_note says if it was reported for an earlier design version)
    #   revised   the Architect revised the design for exactly this finding; NOT re-checked (no claim it is fixed)
    #   accepted  the developer reviewed it and accepted it, with a reason (no longer blocks)
    status: Literal["open", "revised", "accepted"] = "open"
    status_note: str = ""


class LLMFinding(BaseModel):
    severity: Severity
    category: Literal["coverage", "consistency", "completeness", "naming", "quality"]
    message: str = Field(description="The problem, specific and short.")
    elements: list[str] = Field(description='Affected ids/names, e.g. "REQ-4", "UC-2", "Task".')
    suggestion: str = Field(description="A concrete fix.")


class LLMReview(BaseModel):
    findings: list[LLMFinding]
    summary: str = Field(description="Overall assessment in 1-2 sentences.")


class ReviewReport(BaseModel):
    findings: list[Finding] = []
    summary: str = ""
    coverage: dict[str, list[str]] = {}
    # Root causes the Architect was asked to fix but returned the design unchanged for: group key -> design version.
    # While the design is still at that version, asking again would only repeat the same call (the UI says so).
    unchanged_fixes: dict[str, int] = {}

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]
