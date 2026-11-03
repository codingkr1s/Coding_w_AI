"""Canned answers for offline development, UI work and automated tests.

Answers come from llm/fixtures/<task>.json (or .md for free-text tasks). Unknown
structured tasks get the smallest valid instance of the requested schema.
"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

from .base import LLMRequest, LLMResponse, Usage
from .schema import minimal_instance

FIXTURES = Path(__file__).parent / "fixtures"


class MockProvider:
    name = "mock"

    def __init__(self, delay: float = 0.4):
        self.delay = delay

    async def status(self) -> tuple[bool, str]:
        return True, "canned demo answers"

    async def complete(self, model: str, request: LLMRequest) -> LLMResponse:
        await asyncio.sleep(self.delay)
        if request.task == "coordinator.route":
            text = json.dumps(_route(request.messages[-1]["content"]))
        else:
            text = _fixture(request)
        return LLMResponse(text=text, stop_reason="end_turn", usage=Usage(), model="mock:fixtures")


def _fixture(request: LLMRequest) -> str:
    for suffix in (".json", ".md"):
        path = FIXTURES / f"{request.task}{suffix}"
        if path.exists():
            return path.read_text()
    if request.json_schema:
        return json.dumps(minimal_instance(request.json_schema))
    return f"(mock answer for task '{request.task}')"


def _route(prompt: str) -> dict:
    """Keyword routing so mock mode can still exercise every conversation path."""
    phase = re.search(r"Current phase: (\w+)", prompt)
    message = prompt.rsplit("Developer message:", 1)[-1].strip().lower()
    target = "analyst" if phase and phase.group(1) == "requirements" else "architect"
    if re.search(r"\b(approve|looks good|lgtm)\b", message):
        intent = "approve"
    elif message.endswith("?") or message.startswith(("why", "what", "how", "explain")):
        intent = "question"
    else:
        intent = "change"
    return {"target": target, "intent": intent, "restated": message}
