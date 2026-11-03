"""Any model on OpenRouter (one key, many providers, including free models)."""

from __future__ import annotations

import httpx

from .base import LLMRequest, LLMResponse, ProviderError, Usage
from .schema import schema_instruction

API_URL = "https://openrouter.ai/api/v1/chat/completions"


class OpenRouterProvider:
    name = "openrouter"

    def __init__(self, api_key: str | None):
        self._api_key = api_key

    async def status(self) -> tuple[bool, str]:
        if not self._api_key:
            return False, "OPENROUTER_API_KEY is not set"
        return True, "API key configured"

    async def complete(self, model: str, request: LLMRequest) -> LLMResponse:
        if not self._api_key:
            raise ProviderError("OPENROUTER_API_KEY is not set")

        system = request.system
        if request.json_schema:
            system += schema_instruction(request.json_schema)
        body: dict = {
            "model": model,
            "messages": [{"role": "system", "content": system}]
            + [{"role": m["role"], "content": m["content"]} for m in request.messages],
            "max_tokens": request.max_tokens,
            "usage": {"include": True},
        }
        if request.json_schema:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": request.schema_name, "strict": True, "schema": request.json_schema},
            }

        response = await self._post(body)
        if response.status_code == 400 and "response_format" in body:
            # Not every model supports schema enforcement; the prompt still carries the schema.
            body.pop("response_format")
            response = await self._post(body)
        if response.status_code in (401, 402, 403):
            raise ProviderError(f"OpenRouter refused the request ({response.status_code}): {response.text[:200]}")
        if response.status_code == 429 or response.status_code >= 500:
            raise ProviderError(f"OpenRouter error {response.status_code}", retryable=True)
        if response.status_code >= 400:
            raise ProviderError(f"OpenRouter error {response.status_code}: {response.text[:300]}")

        data = response.json()
        if "error" in data:
            raise ProviderError(f"OpenRouter: {data['error'].get('message', data['error'])}", retryable=True)
        choice = data["choices"][0]
        usage = data.get("usage") or {}
        return LLMResponse(
            text=choice["message"].get("content") or "",
            stop_reason="max_tokens" if choice.get("finish_reason") == "length" else "end_turn",
            usage=Usage(
                input_tokens=usage.get("prompt_tokens", 0),
                output_tokens=usage.get("completion_tokens", 0),
                cost_usd=float(usage.get("cost") or 0.0),
            ),
            model=f"openrouter:{data.get('model', model)}",
        )

    async def _post(self, body: dict) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._api_key}", "X-Title": "Wingman"}
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=10)) as client:
                return await client.post(API_URL, headers=headers, json=body)
        except httpx.HTTPError as e:
            raise ProviderError(f"Could not reach OpenRouter: {e}", retryable=True) from e
