"""Why a background job failed, in categories a developer can act on (deterministic, no AI).

The exception types already carry the cause (Wingman's own budget, the provider's spending limit, an LLM that is
unavailable, a reply that never matched the schema, the sandbox …). This turns them into one record:

    category   budget | quota | auth | configuration | provider_unavailable | invalid_output | fallback_offer | sandbox
               | interrupted | internal
    title      one sentence
    detail     the original message (no secrets: provider messages never contain keys)
    recovery   what to do next
    retry      whether running the same step again can help as things are
    resumable  re-running continues cheaply: answers of AI calls that completed before the failure are re-used from
               the project's LLM cache (same inputs -> same cache key), so they are not paid twice

The record is persisted as `meta.last_failure` and cleared when the same step later succeeds.
"""

from __future__ import annotations

import re
import time
from typing import Any

from .llm import BudgetExceededError, LLMUnavailableError, ProviderQuotaError
from .llm.fallback import FallbackConsentRequired

_AUTH = re.compile(r"refused the key|rejected the api key|api key lacks|_API_KEY is not set|permission", re.I)
_CONFIG = re.compile(r"does not serve this model|unknown (gemini )?model|check the model id", re.I)
_TRANSIENT = re.compile(r"temporarily unavailable|rate limit|could not reach|timed out|in-flight budget|overloaded", re.I)
_OUTPUT = re.compile(r"no valid \w+ after \d+ attempts", re.I)
_SANDBOX = re.compile(r"docker|sandbox|container", re.I)


def classify_failure(error: BaseException, label: str, phase: str = "") -> dict[str, Any]:
    message = str(error) or error.__class__.__name__
    base = {"label": label, "phase": phase, "at": time.time(), "detail": message[:600], "resets_at": None}
    if isinstance(error, BudgetExceededError):
        return {**base, "category": "budget", "title": "Wingman's AI budget for this project is reached",
                "recovery": "Raise the limit under Activity & budget, then run the step again. Calls that completed are "
                            "re-used from the cache.", "retry": False, "resumable": True}
    if isinstance(error, ProviderQuotaError):
        return {**base, "category": "quota", "title": "The provider's spending limit is reached",
                "recovery": ("Wait until it resets" + (f" ({error.resets_at})" if error.resets_at else "")
                             + ", then run the step again. Completed calls are re-used from the cache; Wingman does not "
                             "switch to another paid model on its own."),
                "retry": False, "resumable": True, "resets_at": error.resets_at}
    if isinstance(error, FallbackConsentRequired):
        offer = error.offer
        return {**base, "category": "fallback_offer", "offer": offer,
                "title": f"The primary model could not take this step; {offer['model']} could",
                "recovery": (f"Allow {offer['model']} once for the next step and run it again, or wait and retry with the "
                             "primary model. Its calls count against the same budget; nothing switches without you."),
                "retry": True, "resumable": True}
    if isinstance(error, LLMUnavailableError):
        if _AUTH.search(message):
            return {**base, "category": "auth", "title": "The AI provider refused the API key",
                    "recovery": "Check the key in .env (never in the browser), restart Wingman, then run the step again.",
                    "retry": False, "resumable": True}
        if _CONFIG.search(message):
            return {**base, "category": "configuration", "title": "The configured model is not available",
                    "recovery": "Check the model id in config/models.toml, then run the step again.",
                    "retry": False, "resumable": True}
        if _OUTPUT.search(message):
            return {**base, "category": "invalid_output", "title": "The model's answer never matched the expected structure",
                    "recovery": "Run the step again without cached answers. If it keeps failing, the step is too large for "
                                "this model: split the request or simplify the input.", "retry": True, "resumable": True}
        if _TRANSIENT.search(message):
            return {**base, "category": "provider_unavailable", "title": "The AI provider is temporarily unavailable",
                    "recovery": "Wingman already retried with back-off. Try again in a few minutes.", "retry": True,
                    "resumable": True}
        return {**base, "category": "provider_unavailable", "title": "No configured AI model could answer",
                "recovery": "Configure a provider in .env (see .env.example), or use WINGMAN_LLM=mock for offline work.",
                "retry": False, "resumable": True}
    if _SANDBOX.search(message):
        return {**base, "category": "sandbox", "title": "The isolated sandbox could not run",
                "recovery": "Start Docker Desktop (and build the sandbox image once), then run the step again.",
                "retry": False, "resumable": True}
    return {**base, "category": "internal", "title": f"Wingman hit an unexpected error ({error.__class__.__name__})",
            "recovery": "Nothing was approved or applied by the failed step. Open Activity for the details; running it "
                        "again only helps if the input changed.", "retry": False, "resumable": False}


def interrupted(label: str, phase: str) -> dict[str, Any]:
    return {"label": label, "phase": phase, "at": time.time(), "category": "interrupted",
            "title": f"The previous job ({label}) was interrupted by a restart",
            "detail": "The server stopped while the job ran. Nothing it had not finished was saved.",
            "recovery": "Run the step again. AI calls that completed before the restart are re-used from the cache.",
            "retry": True, "resumable": True, "resets_at": None}
