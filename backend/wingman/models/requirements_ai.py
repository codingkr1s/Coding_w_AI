"""AI assistance on requirements: proposals (suggestions) and the explicit AI review.

LLM output shapes (...Out) are kept apart from what is stored, so ids, status and timestamps are never model-made.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .requirements import Requirement, RequirementsDoc


class RequirementSuggestionOut(BaseModel):
    requirement: Requirement = Field(description="The complete improved requirement. Keep its id.")
    rationale: str = Field(description="1-3 sentences: what you changed and why.")


class ReviewIssueOut(BaseModel):
    kind: Literal["unclear", "contradiction", "missing_criteria", "gap", "untestable", "assumption"]
    severity: Literal["high", "medium", "low"]
    title: str = Field(description="The problem in under 10 words.")
    explanation: str = Field(description="1-2 sentences, plain language, no jargon.")
    requirement_ids: list[str] = Field(description="Ids of the affected requirements; empty for a general gap.")
    fix: list[Requirement] = Field(description="Empty, or exactly one corrected requirement (same id) or one new one (id REQ-NEW).")


class RequirementsReviewOut(BaseModel):
    summary: str = Field(description="One sentence about the overall state of the requirements.")
    issues: list[ReviewIssueOut] = Field(description="Only real problems. Empty if the requirements are sound.")


class Suggestion(BaseModel):
    """A proposed change to the requirements document. It changes nothing until the developer accepts it."""

    id: str
    ts: float
    source: Literal["assist", "chat", "review"]
    requirement_id: str | None = None
    title: str
    rationale: str
    base_version: int
    document: RequirementsDoc
    diff: dict[str, list[str]] = {}
    status: Literal["pending", "accepted", "rejected"] = "pending"


class Suggestions(BaseModel):
    items: list[Suggestion] = []


class ReviewIssue(ReviewIssueOut):
    id: str
    status: Literal["open", "accepted", "dismissed"] = "open"


class AiReview(BaseModel):
    """Result of an explicit "Review with AI" run. No stored review means "not reviewed"."""

    status: Literal["in_progress", "no_issues", "issues", "failed"]
    requirements_version: int
    ts: float
    summary: str = ""
    error: str = ""
    issues: list[ReviewIssue] = []
