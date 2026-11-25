"""Coordinator: routes free-form developer messages to the workflow and the evidence that fit them."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .base import Agent, block, prompt

Topic = Literal["requirements", "design", "code", "tests", "verification", "deploy", "runtime", "maintenance",
                "changes", "traceability", "budget", "project", "none"]


class RouteDecision(BaseModel):
    target: Literal["analyst", "architect"]
    intent: Literal["question", "change", "approve", "unclear", "out_of_scope", "other"]
    restated: str = Field(description="The request as one precise instruction for the target agent.")
    # Which project evidence answers a question ("none": the page the developer is on decides).
    topic: Topic = "none"
    # Independent change requests in one message, each as its own instruction (empty: a single request).
    requests: list[str] = Field(default_factory=list, max_length=8)
    # For "unclear": the one question that would resolve it.
    clarification: str = ""


class Coordinator(Agent):
    name = "coordinator"
    title = "Coordinator"

    async def route(self, phase: str, message: str, context: str) -> RouteDecision:
        content = "\n".join([
            f"Current phase: {phase}",
            block("Context", context),
            f"Developer message: {message}",
        ])
        return await self.ask("coordinator.route", prompt("coordinator"), content, RouteDecision, max_tokens=2000)
