"""Google Gemini through the official `google-genai` SDK (Gemini Developer API, AI Studio key)."""

from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx
from google import genai
from google.genai import errors, types

from .base import LLMRequest, LLMResponse, ProviderError, RefusalError, Usage
from .pricing import gemini_cost
from .schema import schema_instruction

_TIMEOUT_MS = 600_000  # long design models; mirrors the OpenRouter provider's 10 minute read timeout

# Finish reasons where Gemini withheld the answer.
_BLOCKED = {"SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION", "IMAGE_SAFETY",
            "IMAGE_PROHIBITED_CONTENT", "LANGUAGE"}

_THINKING_LEVELS = {"low": "LOW", "medium": "MEDIUM", "high": "HIGH", "max": "HIGH"}

_TRANSPORT_ERRORS: tuple[type[BaseException], ...] = (httpx.TransportError, ConnectionError, asyncio.TimeoutError,
                                                      TimeoutError)


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str | None):
        self._client = (
            genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=_TIMEOUT_MS)) if api_key else None
        )

    async def status(self) -> tuple[bool, str]:
        if self._client is None:
            return False, "GEMINI_API_KEY is not set"
        return True, "API key configured"

    async def complete(self, model: str, request: LLMRequest) -> LLMResponse:
        if self._client is None:
            raise ProviderError("GEMINI_API_KEY is not set")

        contents = [
            types.Content(role="model" if m["role"] == "assistant" else "user",
                          parts=[types.Part(text=m["content"])])
            for m in request.messages
        ]
        thinking = _thinking_config(model, request.effort)
        use_schema = request.json_schema is not None

        # Try the richest configuration first and degrade only when Gemini rejects it:
        # 1. native schema enforcement, 2. JSON mode with the schema in the prompt.
        # The router validates the final reply against the Pydantic model either way.
        for attempt in range(3):
            config = self._config(request, use_schema=use_schema, thinking=thinking)
            try:
                response = await self._client.aio.models.generate_content(
                    model=model, contents=contents, config=config)
                break
            except errors.ClientError as e:
                if e.code == 400 and not _is_auth_error(e):
                    if thinking is not None and "thinking" in _message(e).lower():
                        thinking = None  # this model rejects the thinking level; use its default
                        continue
                    if use_schema:
                        use_schema = False  # schema too complex or unsupported for this model
                        continue
                raise _map_client_error(e, model) from e
            except errors.ServerError as e:
                raise ProviderError(f"Gemini API error {e.code}: {_message(e)}", retryable=True) from e
            except _TRANSPORT_ERRORS as e:
                raise ProviderError(f"Could not reach the Gemini API: {type(e).__name__}", retryable=True) from e
        else:  # pragma: no cover - the loop always breaks or raises
            raise ProviderError("Gemini rejected every request configuration")

        return self._parse(response, model)

    def _config(self, request: LLMRequest, *, use_schema: bool, thinking: Any) -> types.GenerateContentConfig:
        system = request.system
        params: dict[str, Any] = {"max_output_tokens": request.max_tokens}
        if request.json_schema:
            params["response_mime_type"] = "application/json"
            if use_schema:
                params["response_json_schema"] = request.json_schema
            else:
                system += schema_instruction(request.json_schema)
        params["system_instruction"] = system
        if thinking is not None:
            params["thinking_config"] = thinking
        return types.GenerateContentConfig(**params)

    def _parse(self, response: Any, model: str) -> LLMResponse:
        feedback = getattr(response, "prompt_feedback", None)
        block = getattr(feedback, "block_reason", None) if feedback else None
        candidates = getattr(response, "candidates", None) or []
        if block and not candidates:
            raise RefusalError(f"Gemini blocked the prompt ({_name(block)})")
        if not candidates:
            raise ProviderError("Gemini returned no candidates", retryable=True)

        candidate = candidates[0]
        finish = _name(getattr(candidate, "finish_reason", None))
        if finish in _BLOCKED:
            raise RefusalError(f"Gemini withheld the answer (finish reason: {finish})")

        parts = getattr(getattr(candidate, "content", None), "parts", None) or []
        text = "".join(p.text for p in parts if getattr(p, "text", None) and not getattr(p, "thought", False))

        if finish == "MAX_TOKENS":
            stop_reason = "max_tokens"  # the router retries with a larger budget
        elif finish in ("STOP", "", "FINISH_REASON_UNSPECIFIED"):
            stop_reason = "end_turn"
            if not text.strip():
                raise ProviderError("Gemini returned an empty reply", retryable=True)
        else:
            raise ProviderError(f"Gemini stopped unexpectedly (finish reason: {finish})")

        return LLMResponse(
            text=text,
            stop_reason=stop_reason,
            usage=_usage(model, getattr(response, "usage_metadata", None)),
            model=f"gemini:{getattr(response, 'model_version', None) or model}",
        )


def _usage(model: str, meta: Any) -> Usage:
    if meta is None:
        return Usage(cost_known=False)
    prompt = getattr(meta, "prompt_token_count", 0) or 0
    # Thinking tokens are billed as output and are reported separately by Gemini.
    output = (getattr(meta, "candidates_token_count", 0) or 0) + (getattr(meta, "thoughts_token_count", 0) or 0)
    cost = gemini_cost(model, prompt, output)
    return Usage(input_tokens=prompt, output_tokens=output, cost_usd=cost or 0.0, cost_known=cost is not None)


def _thinking_config(model: str, effort: str | None) -> types.ThinkingConfig | None:
    """Gemini 3 and later take a thinking level; 2.5 uses a token budget, so it keeps its default."""
    level = _THINKING_LEVELS.get(effort or "")
    match = re.match(r"gemini-(\d+)", model)
    if level is None or match is None or int(match.group(1)) < 3:
        return None
    return types.ThinkingConfig(thinking_level=level)


def _name(value: Any) -> str:
    return str(getattr(value, "name", value) or "")


def _message(e: errors.APIError) -> str:
    return str(getattr(e, "message", None) or e)[:300]


def _is_auth_error(e: errors.ClientError) -> bool:
    text = _message(e)
    return e.code in (401, 403) or "API key not valid" in text or "API_KEY_INVALID" in text


def _map_client_error(e: errors.ClientError, model: str) -> ProviderError:
    if _is_auth_error(e):
        return ProviderError(f"Gemini rejected the API key or its permissions: {_message(e)}")
    if e.code == 404:
        return ProviderError(f"Unknown Gemini model '{model}': {_message(e)}")
    if e.code in (408, 429):
        return ProviderError("Rate limited or timed out at the Gemini API", retryable=True)
    return ProviderError(f"Gemini rejected the request ({e.code}): {_message(e)}")
