"""Routes each agent's LLM calls through its fallback chain.

For structured calls the router validates the reply against the Pydantic model
and, when validation fails, sends the errors back to the same model for a repair
attempt before falling back to the next model in the chain.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable

from pydantic import BaseModel, ValidationError

from .anthropic_provider import AnthropicProvider
from .base import LLMRequest, LLMResponse, Provider, ProviderError, QuotaExhaustedError, Usage
from .gemini_provider import GeminiProvider
from .mock_provider import MockProvider
from .ollama_provider import OllamaProvider
from .openrouter_provider import OpenRouterProvider
from .budget import CallScope, LLMCache
from .fallback import REASON_TEXT, FallbackConsentRequired, eligible_reason, incompatibility
from .router_errors import LLMUnavailableError
from .schema import extract_json, strict_schema

if TYPE_CHECKING:
    from ..config import Settings

MAX_ATTEMPTS = 3          # per model: first try + repair/expansion attempts
TRANSIENT_RETRIES = 2     # extra tries for rate limits / outages
MAX_TOKENS_CEILING = 64000
MAX_RETRY_WAIT_S = 30     # longest Retry-After we wait for inside one request

EventSink = Callable[[dict[str, Any]], None]


class ProviderQuotaError(LLMUnavailableError):
    """The provider's spending limit is reached; the operation stops without trying other models."""

    def __init__(self, message: str, resets_at: str | None = None):
        super().__init__(message + " Nothing was applied by this step; completed work is kept. Continue after the "
                         "budget resets" + (f" ({resets_at})" if resets_at else "") + ".")
        self.resets_at = resets_at


@dataclass
class LLMResult:
    value: Any                      # validated model instance, or text
    model: str                      # "provider:model" that produced it
    usage: Usage = field(default_factory=Usage)
    attempts: int = 1
    truncated: bool = False         # free text cut off at the token limit (never cached)


class LLMRouter:
    def __init__(self, settings: Settings, providers: dict[str, Provider] | None = None):
        self.settings = settings
        self.providers: dict[str, Provider] = providers or {
            "anthropic": AnthropicProvider(settings.anthropic_api_key),
            "gemini": GeminiProvider(settings.gemini_api_key),
            "openrouter": OpenRouterProvider(settings.openrouter_api_key, settings.openrouter_base_url),
            "ollama": OllamaProvider(settings.ollama_url),
            "mock": MockProvider(),
        }

    async def provider_status(self) -> dict[str, dict[str, Any]]:
        result = {}
        for name, provider in self.providers.items():
            ok, detail = await provider.status()
            result[name] = {"ok": ok, "detail": detail}
        return result

    async def provider_budget(self) -> dict[str, Any] | None:
        """The spending limit the provider reports for our key (OpenRouter only; no inference, no cost)."""
        provider = self.providers.get("openrouter")
        if provider is None or not hasattr(provider, "key_info"):
            return None
        if not any(spec.startswith("openrouter:") for chain in self.agent_models().values() for spec in chain):
            return None
        return await provider.key_info()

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
        scope: CallScope | None = None,
    ) -> LLMResult:
        config = self.settings.agent_config(agent)
        json_schema = strict_schema(schema) if schema else None
        failures: list[str] = []

        cache_key = None
        if scope is not None and scope.cache is not None:
            cache_key = LLMCache.key(agent=agent, task=task, chain=config.chain, effort=config.effort, system=system,
                                     messages=messages, schema=json_schema)
            entry = None if scope.fresh else scope.cache.get(cache_key)
            if entry is not None:
                try:
                    value = schema.model_validate(entry["value"]) if schema else str(entry["value"])
                except (ValidationError, KeyError, TypeError):
                    value = None  # the schema changed since: treat as a miss
                if value is not None:
                    scope.operation.cached += 1
                    _emit(on_event, {"type": "llm", "agent": agent, "task": task, "model": entry.get("model", "?"),
                                     "status": "cached", "attempt": 0, "input_tokens": 0, "output_tokens": 0,
                                     "cost_usd": 0.0, "cost_known": True, "seconds": 0.0, "op": scope.operation.op_id})
                    return LLMResult(value, entry.get("model", "cache"), Usage(), 0)

        last_error: ProviderError | None = None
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
                result = await self._complete_with(
                    provider, model, spec, agent=agent, task=task, system=system,
                    messages=messages, schema=schema, json_schema=json_schema,
                    max_tokens=max_tokens, effort=config.effort, on_event=on_event, scope=scope,
                )
                if cache_key is not None and scope is not None and scope.cache is not None and not result.truncated:
                    stored = result.value.model_dump(mode="json") if isinstance(result.value, BaseModel) else result.value
                    scope.cache.put(cache_key, {"value": stored, "model": result.model, "agent": agent, "task": task})
                return result
            except QuotaExhaustedError as e:
                # A spending limit (e.g. the university's daily budget) is not a reason to try another model.
                _emit(on_event, {"type": "llm", "agent": agent, "task": task, "model": spec, "status": "failed",
                                 "error": str(e)})
                raise ProviderQuotaError(str(e), resets_at=e.resets_at) from e
            except ProviderError as e:
                last_error = e
                failures.append(f"{spec}: {e}")
                _emit(on_event, {"type": "llm", "agent": agent, "task": task, "model": spec,
                                 "status": "failed", "error": str(e)})

        message = ("No model could complete this step. " + " | ".join(failures)
                   + ". Configure a provider in .env (see .env.example) or set WINGMAN_LLM=mock.")
        fallback = await self._fallback(
            config.chain, last_error, message, agent=agent, task=task, system=system, messages=messages, schema=schema,
            json_schema=json_schema, max_tokens=max_tokens, effort=config.effort, on_event=on_event, scope=scope)
        if fallback is not None:
            return fallback
        raise LLMUnavailableError(message)

    async def _fallback(
        self, chain: list[str], error: ProviderError | None, message: str, *, agent: str, task: str, system: str,
        messages: list[dict[str, Any]], schema: type[BaseModel] | None, json_schema: dict | None, max_tokens: int,
        effort: str | None, on_event: EventSink | None, scope: CallScope | None,
    ) -> LLMResult | None:
        """The project's explicitly authorised fallback (llm/fallback.py), or None when it must not or cannot be used."""
        grant = scope.fallback if scope is not None else None
        if grant is None or grant.config is None or grant.policy == "disabled":
            return None
        cfg = grant.config
        reason = eligible_reason(error, chain, cfg)
        if reason is None:
            return None
        base = {"type": "llm", "agent": agent, "task": task, "model": cfg.model, "fallback_from": chain[0] if chain else "",
                "fallback_reason": reason, **({"op": scope.operation.op_id} if scope else {})}
        provider = self.providers.get(cfg.provider)
        problem = incompatibility(cfg, schema_required=schema is not None, system=system, messages=messages,
                                  max_tokens=max_tokens)
        if provider is None:
            problem = f"provider '{cfg.provider}' is unknown"
        elif problem is None:
            ok, detail = await provider.status()
            problem = None if ok else f"it is not configured ({detail})"
        if problem is not None:
            _emit(on_event, {**base, "status": "fallback_rejected", "error": problem})
            raise LLMUnavailableError(f"{message} The fallback {cfg.model} was not used: {problem}.")
        if not grant.allowed:
            _emit(on_event, {**base, "status": "fallback_offered"})
            raise FallbackConsentRequired(
                f"{message} A fallback model ({cfg.model}) could take this step because {REASON_TEXT[reason]}; this "
                "project asks before switching.",
                {"model": cfg.model, "reason": reason, "reason_text": REASON_TEXT[reason], "from": chain[0] if chain else ""})
        key = None
        if scope is not None and scope.cache is not None:
            # Stored under the FALLBACK model's identity: a later run on the primary never reuses it as its own answer.
            key = LLMCache.key(agent=agent, task=task, chain=[cfg.model], effort=effort, system=system,
                               messages=messages, schema=json_schema)
            entry = None if scope.fresh else scope.cache.get(key)
            if entry is not None:
                try:
                    value = schema.model_validate(entry["value"]) if schema else str(entry["value"])
                except (ValidationError, KeyError, TypeError):
                    value = None
                if value is not None:
                    scope.operation.cached += 1
                    _emit(on_event, {**base, "model": entry.get("model", cfg.model), "status": "cached", "attempt": 0,
                                     "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "cost_known": True,
                                     "seconds": 0.0})
                    return LLMResult(value, entry.get("model", cfg.model), Usage(), 0)
        _emit(on_event, {**base, "status": "fallback_started"})

        def tagged(event: dict[str, Any]) -> None:
            _emit(on_event, {**event, "fallback_from": base["fallback_from"], "fallback_reason": reason})

        try:
            result = await self._complete_with(
                provider, cfg.model.partition(":")[2], cfg.model, agent=agent, task=task, system=system, messages=messages,
                schema=schema, json_schema=json_schema, max_tokens=max_tokens, effort=effort, on_event=tagged, scope=scope,
                ceiling=cfg.max_output_tokens)
        except QuotaExhaustedError as e:
            raise ProviderQuotaError(f"{message} The fallback {cfg.model} is out of quota too: {e}") from e
        except ProviderError as e:
            raise LLMUnavailableError(f"{message} The fallback {cfg.model} failed as well: {e}") from e
        if key is not None and scope is not None and scope.cache is not None:
            stored = result.value.model_dump(mode="json") if isinstance(result.value, BaseModel) else result.value
            scope.cache.put(key, {"value": stored, "model": result.model, "agent": agent, "task": task,
                                  "fallback_from": base["fallback_from"], "fallback_reason": reason})
        if grant.on_used is not None:
            grant.on_used({"model": cfg.model, "reason": reason, "agent": agent, "task": task})
        return result

    async def _complete_with(
        self, provider: Provider, model: str, spec: str, *, agent: str, task: str, system: str,
        messages: list[dict[str, Any]], schema: type[BaseModel] | None, json_schema: dict | None,
        max_tokens: int, effort: str | None, on_event: EventSink | None, scope: CallScope | None = None,
        ceiling: int = MAX_TOKENS_CEILING,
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
            response = await self._call(provider, model, request, scope)
            total.add(response.usage)
            _emit(on_event, {
                "type": "llm", "agent": agent, "task": task, "model": response.model,
                "status": "ok", "attempt": attempt,
                "input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens,
                "cost_usd": round(response.usage.cost_usd, 5),
                "cost_known": response.usage.cost_known,
                "seconds": round(time.monotonic() - started, 1),
                **({"op": scope.operation.op_id} if scope else {}),
            })

            if schema is None:
                result = LLMResult(response.text, response.model, total, attempt)
                result.truncated = response.stop_reason == "max_tokens"
                return result
            try:
                value = schema.model_validate(extract_json(response.text))
                return LLMResult(value, response.model, total, attempt)
            except (ValueError, ValidationError) as e:
                last_error = _short_error(e)

            if response.stop_reason == "max_tokens" and max_tokens < ceiling:
                # Output was cut off: same conversation, more room.
                max_tokens = min(max_tokens * 2, ceiling)
                continue
            conversation = conversation + [
                _assistant_turn(provider.name, response),
                {"role": "user", "content": (
                    f"Your reply did not match the required JSON schema:\n{last_error}\n"
                    "Reply again with the complete, corrected JSON object only."
                )},
            ]

        raise ProviderError(f"no valid {schema.__name__} after {MAX_ATTEMPTS} attempts ({last_error})")

    async def _call(self, provider: Provider, model: str, request: LLMRequest, scope: CallScope | None = None) -> LLMResponse:
        for retry in range(TRANSIENT_RETRIES + 1):
            if scope is not None:
                scope.check()      # before every request, retries included: a limit is never overrun
                scope.counted()
            try:
                return await provider.complete(model, request)
            except ProviderError as e:
                if not e.retryable or retry == TRANSIENT_RETRIES:
                    raise
                # Respect Retry-After (capped: a long wait is better handled by the developer than by a hung job).
                wait = min(e.retry_after, MAX_RETRY_WAIT_S) if e.retry_after is not None else 2 ** (retry + 1)
                await asyncio.sleep(wait)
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
