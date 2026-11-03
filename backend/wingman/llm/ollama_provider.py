"""Local models through Ollama: free, offline, slower and weaker than frontier models."""

from __future__ import annotations

import httpx

from .base import LLMRequest, LLMResponse, ProviderError, Usage
from .schema import schema_instruction

# Ollama's default context window is small and silently truncates long prompts.
CONTEXT_TOKENS = 32768


class OllamaProvider:
    name = "ollama"

    def __init__(self, base_url: str):
        self._url = base_url

    async def status(self) -> tuple[bool, str]:
        try:
            async with httpx.AsyncClient(timeout=1.0) as client:
                response = await client.get(f"{self._url}/api/tags")
            names = [m["name"] for m in response.json().get("models", [])]
        except (httpx.HTTPError, ValueError):
            return False, f"Ollama is not running at {self._url}"
        if not names:
            return False, "Ollama is running but no model is pulled"
        return True, "running: " + ", ".join(names[:5])

    async def complete(self, model: str, request: LLMRequest) -> LLMResponse:
        system = request.system
        if request.json_schema:
            system += schema_instruction(request.json_schema)
        body: dict = {
            "model": model,
            "messages": [{"role": "system", "content": system}]
            + [{"role": m["role"], "content": m["content"]} for m in request.messages],
            "stream": False,
            "options": {"num_ctx": CONTEXT_TOKENS, "num_predict": request.max_tokens},
        }
        if request.json_schema:
            body["format"] = request.json_schema

        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(900, connect=5)) as client:
                response = await client.post(f"{self._url}/api/chat", json=body)
        except httpx.HTTPError as e:
            raise ProviderError(f"Could not reach Ollama: {e}", retryable=True) from e
        if response.status_code == 404:
            raise ProviderError(f"Model '{model}' is not pulled. Run: ollama pull {model}")
        if response.status_code >= 400:
            raise ProviderError(f"Ollama error {response.status_code}: {response.text[:300]}")

        data = response.json()
        return LLMResponse(
            text=data.get("message", {}).get("content", ""),
            stop_reason="max_tokens" if data.get("done_reason") == "length" else "end_turn",
            usage=Usage(input_tokens=data.get("prompt_eval_count", 0), output_tokens=data.get("eval_count", 0)),
            model=f"ollama:{model}",
        )
