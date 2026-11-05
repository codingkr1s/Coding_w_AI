"""Types shared by all LLM providers.

Messages are plain dicts: {"role": "user" | "assistant", "content": str}.
An assistant message may also carry "native": (provider_name, content) with the
provider's original content blocks. Providers replay those unchanged when the
conversation continues on the same provider (Claude requires thinking blocks to
be passed back untouched).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    # False when the price of the model is not in pricing.py: cost_usd then undercounts.
    cost_known: bool = True

    def add(self, other: Usage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cost_usd += other.cost_usd
        self.cost_known = self.cost_known and other.cost_known


@dataclass
class LLMRequest:
    system: str
    messages: list[dict[str, Any]]
    task: str
    json_schema: dict | None = None
    schema_name: str = "output"
    max_tokens: int = 16000
    effort: str | None = None


@dataclass
class LLMResponse:
    text: str
    stop_reason: str
    usage: Usage
    model: str
    native_assistant: Any = None


class ProviderError(Exception):
    """A provider could not complete a request. `retryable` marks transient failures."""

    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class RefusalError(ProviderError):
    """The model declined the request (safety classifier)."""


class Provider(Protocol):
    name: str

    async def status(self) -> tuple[bool, str]:
        """Return (usable, human-readable detail)."""

    async def complete(self, model: str, request: LLMRequest) -> LLMResponse: ...
