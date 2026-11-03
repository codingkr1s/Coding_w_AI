"""Coordinator: routes free-form developer messages to the agent that owns the topic."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .base import Agent, block, prompt


class RouteDecision(BaseModel):
    target: Literal["analyst", "architect"]
    intent: Literal["question", "change", "approve", "other"]
    restated: str = Field(description="The request as one precise instruction for the target agent.")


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
