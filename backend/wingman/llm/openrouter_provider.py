"""OpenRouter (OpenAI-compatible chat completions), used for the university-approved DeepSeek model.

What this adapter does that a plain HTTP call would not:
- classifies OpenRouter's errors (docs: api-reference/errors): 402 / budget-403 = spending limit reached (never
  retried, never answered by another model), 401 / other 403 = authentication, 429 / 502 / 503 / 408 = transient
  (honouring Retry-After), 400 = permanent;
- treats errors delivered with HTTP 200 (top-level `error`, or `choices[0].error` / finish_reason "error") as errors;
- asks for native structured output (`response_format: json_schema, strict`) and pins routing to endpoints that
  support it (`provider.require_parameters`); the schema also travels in the prompt, and the router validates every
  reply against the Pydantic model anyway;
- maps Wingman's per-agent effort to OpenRouter's `reasoning.effort` and excludes the reasoning text from the reply
  (it is billed as output either way; we only need the answer);
- reads usage including the reported cost, reasoning tokens and cached prompt tokens.
The API key is only ever placed in the Authorization header; it never appears in messages, errors or logs.
"""

from __future__ import annotations

from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from .base import LLMRequest, LLMResponse, ProviderError, QuotaExhaustedError, RefusalError, Usage
from .schema import schema_instruction

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"

# Wingman effort (config/models.toml) -> OpenRouter reasoning effort. Reasoning tokens count against max_tokens and
# are billed as output, so the mapping stays one step below the nominal level; "none" disables reasoning.
REASONING_EFFORT = {"none": "none", "low": "minimal", "medium": "low", "high": "medium", "max": "high"}

_BUDGET_SOURCES = {"openrouter_key_limit", "openrouter_guardrail_budget", "openrouter_workspace_budget"}


class OpenRouterProvider:
    name = "openrouter"

    def __init__(self, api_key: str | None, base_url: str | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self._api_key = api_key
        self._base = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self._transport = transport                 # tests inject recorded responses here
        self._no_schema: set[str] = set()            # models whose endpoints rejected response_format (asked once)

    async def status(self) -> tuple[bool, str]:
        if not self._api_key:
            return False, "OPENROUTER_API_KEY is not set"
        return True, "API key configured"

    async def key_info(self) -> dict[str, Any] | None:
        """Spending limits of the key (no inference, no cost): the university's daily budget lives here."""
        if not self._api_key:
            return None
        try:
            async with self._client(timeout=20) as client:
                r = await client.get(f"{self._base}/key", headers=self._headers())
        except httpx.HTTPError:
            return None
        if r.status_code != 200:
            return None
        data = r.json().get("data", {})
        budget = data.get("effective_budget") or {}
        return {"limit_usd": budget.get("limit_usd", data.get("limit")),
                "remaining_usd": budget.get("remaining_usd", data.get("limit_remaining")),
                "spent_today_usd": budget.get("spend_usd", data.get("usage_daily")),
                "reset_interval": budget.get("reset_interval", data.get("limit_reset")),
                "resets_at": budget.get("resets_at")}

    async def complete(self, model: str, request: LLMRequest) -> LLMResponse:
        if not self._api_key:
            raise ProviderError("OPENROUTER_API_KEY is not set")
        body = self._body(model, request, schema=request.json_schema is not None and model not in self._no_schema)
        response = await self._post(body)
        if response.status_code == 400 and "response_format" in body and _mentions_response_format(response):
            # This model's endpoints do not support structured output: remember it (asked once per process) and
            # send the schema in the prompt only. The router still validates the reply against the Pydantic model.
            self._no_schema.add(model)
            body = self._body(model, request, schema=False)
            response = await self._post(body)
        if response.status_code != 200:
            raise _classify(response)
        try:
            data = response.json()
        except ValueError:
            raise ProviderError("OpenRouter returned a response that is not JSON", retryable=True) from None
        if "error" in data and not data.get("choices"):
            raise _classify(response, data["error"])
        choice = (data.get("choices") or [{}])[0]
        if choice.get("error") or choice.get("finish_reason") == "error":
            raise _classify(response, choice.get("error") or {"message": "the provider failed while answering"})
        message = choice.get("message") or {}
        if message.get("refusal"):
            raise RefusalError(f"The model declined: {str(message['refusal'])[:200]}")
        usage = data.get("usage") or {}
        cost = usage.get("cost")
        finish = choice.get("finish_reason")
        return LLMResponse(
            text=message.get("content") or "",
            stop_reason="max_tokens" if finish == "length" else "end_turn",
            usage=Usage(
                input_tokens=int(usage.get("prompt_tokens") or 0),
                output_tokens=int(usage.get("completion_tokens") or 0),
                cost_usd=float(cost or 0.0),
                cost_known=cost is not None,
            ),
            model=f"openrouter:{data.get('model', model)}",
        )

    # ------------------------------------------------------------------ request building

    def _body(self, model: str, request: LLMRequest, *, schema: bool) -> dict[str, Any]:
        system = request.system
        if request.json_schema:
            system += schema_instruction(request.json_schema)
        body: dict[str, Any] = {
            "model": model,                     # exactly the configured model: no `models` fallback list, no auto router
            "messages": [{"role": "system", "content": system}]
            + [{"role": m["role"], "content": m["content"]} for m in request.messages],
            "max_tokens": request.max_tokens,
            "temperature": 0.2,                 # artefacts should be stable; repairs vary through the error feedback
        }
        effort = REASONING_EFFORT.get((request.effort or "medium").lower(), "low")
        body["reasoning"] = {"effort": effort, "exclude": True} if effort != "none" else {"enabled": False}
        if schema and request.json_schema:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": request.schema_name, "strict": True, "schema": request.json_schema},
            }
            body["provider"] = {"require_parameters": True}   # only endpoints that honour response_format
        return body

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}", "X-Title": "Wingman"}

    def _client(self, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10), transport=self._transport)

    async def _post(self, body: dict) -> httpx.Response:
        try:
            async with self._client(timeout=600) as client:
                return await client.post(f"{self._base}/chat/completions", headers=self._headers(), json=body)
        except httpx.TimeoutException as e:
            raise ProviderError("OpenRouter did not answer in time", retryable=True) from e
        except httpx.HTTPError as e:
            raise ProviderError(f"Could not reach OpenRouter ({e.__class__.__name__})", retryable=True) from e


def _mentions_response_format(response: httpx.Response) -> bool:
    text = response.text.lower()
    return "response_format" in text or "json_schema" in text or "structured" in text


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            from datetime import datetime, timezone
            return max(0.0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError):
            return None


def _classify(response: httpx.Response, error: Any = None) -> ProviderError:
    """Turn an OpenRouter error (any HTTP status, or an error inside a 200 body) into the right ProviderError."""
    if error is None:
        try:
            error = response.json().get("error") or {}
        except ValueError:
            error = {}
    if not isinstance(error, dict):
        error = {"message": str(error)}
    code = int(error.get("code") or response.status_code or 0)
    if response.status_code != 200:
        code = response.status_code
    meta = error.get("metadata") or {}
    message = str(error.get("message") or response.reason_phrase or "error")[:240]
    after = _retry_after(response)
    source = meta.get("limit_source")
    if code == 402 and after is not None and meta.get("reason") == "in_flight_budget_exhausted":
        return ProviderError(f"OpenRouter is briefly over its in-flight budget ({message})", retryable=True, retry_after=after)
    if code == 402 or source in _BUDGET_SOURCES or meta.get("error_type") == "payment_required":
        resets = meta.get("resets_at")
        return QuotaExhaustedError(
            "The OpenRouter spending limit is reached"
            + (f" ({source.replace('openrouter_', '').replace('_', ' ')})" if source else "")
            + (f"; it resets at {resets}" if resets else "") + ".", resets_at=resets)
    if code in (401, 403):
        return ProviderError(f"OpenRouter refused the key ({code}): {message}. Check OPENROUTER_API_KEY.")
    if code in (408, 429, 500, 502, 503, 504):
        return ProviderError(f"OpenRouter is temporarily unavailable ({code}): {message}", retryable=True, retry_after=after)
    if code == 404:
        return ProviderError(f"OpenRouter does not serve this model ({message}). Check the model id in config/models.toml.")
    return ProviderError(f"OpenRouter rejected the request ({code}): {message}")

