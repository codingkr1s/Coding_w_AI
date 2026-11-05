"""Routes each agent's LLM calls through its fallback chain.

For structured calls the router validates the reply against the Pydantic model
and, when validation fails, sends the errors back to the same model for a repair
attempt before falling back to the next model in the chain.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from ..config import Settings
from .anthropic_provider import AnthropicProvider
from .base import LLMRequest, LLMResponse, Provider, ProviderError, Usage
from .gemini_provider import GeminiProvider
from .mock_provider import MockProvider
from .ollama_provider import OllamaProvider
from .openrouter_provider import OpenRouterProvider
from .schema import extract_json, strict_schema

MAX_ATTEMPTS = 3          # per model: first try + repair/expansion attempts
TRANSIENT_RETRIES = 2     # extra tries for rate limits / outages
MAX_TOKENS_CEILING = 64000

EventSink = Callable[[dict[str, Any]], None]


class LLMUnavailableError(Exception):
    """No model in the agent's chain could complete the request."""


@dataclass
class LLMResult:
    value: Any                      # validated model instance, or text
    model: str                      # "provider:model" that produced it
    usage: Usage = field(default_factory=Usage)
    attempts: int = 1


class LLMRouter:
    def __init__(self, settings: Settings, providers: dict[str, Provider] | None = None):
        self.settings = settings
        self.providers: dict[str, Provider] = providers or {
            "anthropic": AnthropicProvider(settings.anthropic_api_key),
            "gemini": GeminiProvider(settings.gemini_api_key),
            "openrouter": OpenRouterProvider(settings.openrouter_api_key),
            "ollama": OllamaProvider(settings.ollama_url),
            "mock": MockProvider(),
        }

    async def provider_status(self) -> dict[str, dict[str, Any]]:
        result = {}
        for name, provider in self.providers.items():
            ok, detail = await provider.status()
            result[name] = {"ok": ok, "detail": detail}
        return result

    def agent_models(self) -> dict[str, list[str]]:
        names = set(self.settings.agents) | {"coordinator", "analyst", "architect", "reviewer", "engineer", "tester", "devops"}
        return {name: self.settings.agent_config(name).chain for name in sorted(names)}

    async def complete(
        self,
        *,
        agent: str,
        task: str,
        system: str,
        messages: list[dict[str, Any]],
        schema: type[BaseModel] | None = None,
        max_tokens: int = 16000,
        on_event: EventSink | None = None,
    ) -> LLMResult:
        config = self.settings.agent_config(agent)
        json_schema = strict_schema(schema) if schema else None
        failures: list[str] = []

        for spec in config.chain:
            provider_name, _, model = spec.partition(":")
            provider = self.providers.get(provider_name)
            if provider is None:
                failures.append(f"{spec}: unknown provider '{provider_name}'")
                continue
            ok, detail = await provider.status()
            if not ok:
                failures.append(f"{spec}: {detail}")
                continue
            try:
                return await self._complete_with(
                    provider, model, spec, agent=agent, task=task, system=system,
                    messages=messages, schema=schema, json_schema=json_schema,
                    max_tokens=max_tokens, effort=config.effort, on_event=on_event,
                )
            except ProviderError as e:
                failures.append(f"{spec}: {e}")
                _emit(on_event, {"type": "llm", "agent": agent, "task": task, "model": spec,
                                 "status": "failed", "error": str(e)})

        raise LLMUnavailableError(
            "No model could complete this step. " + " | ".join(failures)
            + ". Configure a provider in .env (see .env.example) or set WINGMAN_LLM=mock."
        )

    async def _complete_with(
        self, provider: Provider, model: str, spec: str, *, agent: str, task: str, system: str,
        messages: list[dict[str, Any]], schema: type[BaseModel] | None, json_schema: dict | None,
        max_tokens: int, effort: str | None, on_event: EventSink | None,
    ) -> LLMResult:
        conversation = list(messages)
        total = Usage()
        last_error = ""

        for attempt in range(1, MAX_ATTEMPTS + 1):
            request = LLMRequest(
                system=system, messages=conversation, task=task, json_schema=json_schema,
                schema_name=schema.__name__ if schema else "output", max_tokens=max_tokens, effort=effort,
            )
            started = time.monotonic()
            response = await self._call(provider, model, request)
            total.add(response.usage)
            _emit(on_event, {
                "type": "llm", "agent": agent, "task": task, "model": response.model,
                "status": "ok", "attempt": attempt,
                "input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens,
                "cost_usd": round(response.usage.cost_usd, 5),
                "cost_known": response.usage.cost_known,
                "seconds": round(time.monotonic() - started, 1),
            })

            if schema is None:
                return LLMResult(response.text, response.model, total, attempt)
            try:
                value = schema.model_validate(extract_json(response.text))
                return LLMResult(value, response.model, total, attempt)
            except (ValueError, ValidationError) as e:
                last_error = _short_error(e)

            if response.stop_reason == "max_tokens" and max_tokens < MAX_TOKENS_CEILING:
                # Output was cut off: same conversation, more room.
                max_tokens = min(max_tokens * 2, MAX_TOKENS_CEILING)
                continue
            conversation = conversation + [
                _assistant_turn(provider.name, response),
                {"role": "user", "content": (
                    f"Your reply did not match the required JSON schema:\n{last_error}\n"
                    "Reply again with the complete, corrected JSON object only."
                )},
            ]

        raise ProviderError(f"no valid {schema.__name__} after {MAX_ATTEMPTS} attempts ({last_error})")

    async def _call(self, provider: Provider, model: str, request: LLMRequest) -> LLMResponse:
        for retry in range(TRANSIENT_RETRIES + 1):
            try:
                return await provider.complete(model, request)
            except ProviderError as e:
                if not e.retryable or retry == TRANSIENT_RETRIES:
                    raise
                await asyncio.sleep(2 ** (retry + 1))
        raise AssertionError("unreachable")


def _assistant_turn(provider_name: str, response: LLMResponse) -> dict[str, Any]:
    turn: dict[str, Any] = {"role": "assistant", "content": response.text or "(empty reply)"}
    if response.native_assistant is not None:
        turn["native"] = (provider_name, response.native_assistant)
    return turn


def _short_error(error: Exception) -> str:
    if isinstance(error, ValidationError):
        lines = [f"- {'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in error.errors()[:12]]
        return "\n".join(lines)
    return str(error)


def _emit(sink: EventSink | None, event: dict[str, Any]) -> None:
    if sink is not None:
        sink(event)
