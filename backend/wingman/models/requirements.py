"""P1 artefacts: clarifying questions and the requirements document."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ClarifyingQuestion(BaseModel):
    id: str = Field(description='Sequential id across all rounds, e.g. "Q1", "Q2".')
    question: str = Field(description="One concrete question about one ambiguity.")
    why: str = Field(description="Why the answer changes the requirements or the design (one sentence).")
    options: list[str] = Field(description="2-4 short suggested answers the developer can pick.")
    default: str = Field(description="The assumption used if the developer skips the question.")


class ClarificationRound(BaseModel):
    understanding: str = Field(description="Your current understanding of the product, 1-3 sentences.")
    questions: list[ClarifyingQuestion] = Field(description="Only questions whose answers matter; empty when ready.")
    ready_to_draft: bool = Field(description="True when the remaining ambiguity is small enough to draft requirements.")


class Answer(BaseModel):
    question_id: str
    question: str
    answer: str
    used_default: bool = False


class AnsweredRound(BaseModel):
    understanding: str
    questions: list[ClarifyingQuestion]
    answers: list[Answer] = []


class Clarifications(BaseModel):
    rounds: list[AnsweredRound] = []


class UserRole(BaseModel):
    name: str = Field(description="A role, not a job title or person, e.g. 'Customer'.")
    description: str


class Requirement(BaseModel):
    id: str = Field(description='Stable id "REQ-<n>". Never renumber existing requirements.')
    title: str = Field(description="Short name, 2-6 words.")
    statement: str = Field(description='Atomic, testable sentence: "The system shall ...".')
    type: Literal["functional", "non-functional"]
    priority: Literal["must", "should", "could"]
    acceptance_criteria: list[str] = Field(description='1-4 criteria, each "Given ..., when ..., then ...".')
    source: list[str] = Field(description='Provenance, e.g. "description", "Q3", "developer edit".')


class RequirementsDoc(BaseModel):
    summary: str = Field(description="What the product is and who it is for, 2-4 sentences.")
    user_roles: list[UserRole]
    requirements: list[Requirement]
    assumptions: list[str] = Field(description="Decisions taken without explicit confirmation.")
    out_of_scope: list[str] = Field(description="Things deliberately not built.")


class RequirementsRevision(BaseModel):
    document: RequirementsDoc
    change_summary: str = Field(description="What changed and why, referencing requirement ids.")
