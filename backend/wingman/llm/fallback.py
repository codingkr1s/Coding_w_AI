"""An explicitly authorised fallback model for when the primary model cannot complete a step.

The primary chain (config/models.toml, the university-approved DeepSeek model) is unchanged. The fallback is a
separate, optional model ([fallback] in models.toml or WINGMAN_FALLBACK_MODEL) and every project decides how it may be
used:

    disabled   never (default)
    ask        the step stops with an offer; the developer allows the fallback once, then runs the step again
    auto       used without asking, only after the developer switched this on for the project

It is considered only for failures another model can actually help with:

    provider_unavailable  outage, overload, timeouts (after the router's own bounded retries)
    rate_limited          only when the fallback is on a DIFFERENT provider (a separate, authorised key)
    unsupported_mode      the primary model rejected the structured response mode
    invalid_output        the reply never matched the schema after the bounded repair attempts

and never for: Wingman's budget, the provider's spending limit (the key owner's limit), a refused or missing key, a
wrong model id, a safety refusal, cancellation, or anything that is not a provider error (invalid input, approvals).

Before it is used, the fallback must fit the request: structured output when a schema is required, the estimated
input within its context window, the requested output within its output limit. Its answer is validated against the
same Pydantic schema as the primary's. Budget checks apply to its calls exactly as to the primary's.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

from .base import ProviderError, QuotaExhaustedError, RefusalError
from .router_errors import LLMUnavailableError

POLICIES = ("disabled", "ask", "auto")

_AUTH = re.compile(r"refused the key|rejected the api key|api key lacks|_API_KEY is not set|permission|unauthori[sz]ed|\b401\b|\b403\b", re.I)
_CONFIG = re.compile(r"does not serve this model|unknown (gemini )?model|check the model id|model not found", re.I)
_RATE = re.compile(r"rate limit|\b429\b|too many requests", re.I)
_MODE = re.compile(r"response_format|json_schema|structured output|response mode", re.I)
_OUTPUT = re.compile(r"no valid \w+ after \d+ attempts", re.I)

REASON_TEXT = {
    "provider_unavailable": "the primary provider was unavailable",
    "rate_limited": "the primary provider rate-limited the request",
    "unsupported_mode": "the primary model rejected the structured response mode",
    "invalid_output": "the primary model's answer never matched the required structure",
}


@dataclass(frozen=True)
class FallbackConfig:
    """The fallback model and what it can do (declared in models.toml; never guessed from the name)."""

    model: str                          # "provider:model"
    structured: bool = True             # supports JSON-schema / JSON output
    context_tokens: int = 128_000
    max_output_tokens: int = 32_000

    @property
    def provider(self) -> str:
        return self.model.partition(":")[0]

    def as_dict(self) -> dict[str, Any]:
        return {"model": self.model, "structured": self.structured, "context_tokens": self.context_tokens,
                "max_output_tokens": self.max_output_tokens}


@dataclass
class FallbackGrant:
    """What the current operation may do. Built per call scope from the project's policy and consent."""

    config: FallbackConfig | None
    policy: str = "disabled"
    consented: bool = False             # "ask": the developer allowed it once for this operation
    on_used: Callable[[dict[str, Any]], None] | None = None

    @property
    def allowed(self) -> bool:
        return self.config is not None and (self.policy == "auto" or (self.policy == "ask" and self.consented))


class FallbackConsentRequired(LLMUnavailableError):
    """The primary failed in a way the fallback could help with; the project asks before switching."""

    def __init__(self, message: str, offer: dict[str, Any]):
        super().__init__(message)
        self.offer = offer


def eligible_reason(error: BaseException | None, primary: list[str], fallback: FallbackConfig) -> str | None:
    """Why the fallback may help with this failure of the primary chain, or None if it must not be used."""
    if error is None or not isinstance(error, ProviderError):
        return None                     # no provider answered at all (not configured), or not a provider failure
    if isinstance(error, (QuotaExhaustedError, RefusalError)):
        return None
    message = str(error)
    if _AUTH.search(message) or _CONFIG.search(message):
        return None
    if fallback.model in primary:
        return None                     # already tried as part of the primary chain
    if _OUTPUT.search(message):
        return "invalid_output"
    if _MODE.search(message) and not error.retryable:
        return "unsupported_mode"
    if error.retryable:
        if _RATE.search(message):
            providers = {spec.partition(":")[0] for spec in primary}
            return "rate_limited" if fallback.provider not in providers else None
        return "provider_unavailable"
    return None


def incompatibility(config: FallbackConfig, *, schema_required: bool, system: str, messages: list[dict[str, Any]],
                    max_tokens: int) -> str | None:
    """Why the fallback cannot take this request without being less reliable, or None if it fits."""
    if schema_required and not config.structured:
        return "it does not support structured (JSON) output, which this step requires"
    estimated = (len(system) + sum(len(str(m.get("content", ""))) for m in messages)) // 4
    if estimated > config.context_tokens:
        return f"the input (about {estimated:,} tokens) exceeds its context window ({config.context_tokens:,})"
    if max_tokens > config.max_output_tokens:
        return f"the step needs up to {max_tokens:,} output tokens; it allows {config.max_output_tokens:,}"
    return None
