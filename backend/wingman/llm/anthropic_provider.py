"""Claude through the official Anthropic SDK."""

from __future__ import annotations

from typing import Any

import anthropic

from .base import LLMRequest, LLMResponse, ProviderError, RefusalError, Usage
from .pricing import anthropic_cost
from .schema import schema_instruction

# Models that accept the server-side refusal fallback in its "default" form:
# if a safety classifier declines, the API re-runs the request on the model
# Anthropic recommends for that refusal category, inside the same call.
_FALLBACK_MODELS = {"claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}
_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str | None):
        self._client = anthropic.AsyncAnthropic(api_key=api_key, max_retries=2) if api_key else None

    async def status(self) -> tuple[bool, str]:
        if self._client is None:
            return False, "ANTHROPIC_API_KEY is not set"
        return True, "API key configured"

    async def complete(self, model: str, request: LLMRequest) -> LLMResponse:
        if self._client is None:
            raise ProviderError("ANTHROPIC_API_KEY is not set")

        params: dict[str, Any] = {
            "model": model,
            "max_tokens": request.max_tokens,
            "system": request.system,
            "messages": [_to_native(m) for m in request.messages],
            # Agents resend long, stable prompts; cache the prefix.
            "cache_control": {"type": "ephemeral"},
        }
        output_config: dict[str, Any] = {}
        if request.effort:
            output_config["effort"] = request.effort
        if request.json_schema:
            output_config["format"] = {"type": "json_schema", "schema": request.json_schema}
        if output_config:
            params["output_config"] = output_config
        if model in _FALLBACK_MODELS:
            params["betas"] = [_FALLBACK_BETA]
            params["fallbacks"] = "default"

        try:
            try:
                message = await self._stream(params)
            except anthropic.BadRequestError:
                if "format" not in output_config:
                    raise
                # Schema rejected by strict mode (e.g. too complex): ask for the JSON in
                # the prompt instead; the router still validates the reply.
                output_config.pop("format")
                if not output_config:
                    params.pop("output_config")
                params["system"] = request.system + schema_instruction(request.json_schema or {})
                message = await self._stream(params)
        except anthropic.AuthenticationError as e:
            raise ProviderError(f"Anthropic rejected the API key: {e.message}") from e
        except anthropic.PermissionDeniedError as e:
            raise ProviderError(f"API key lacks permission: {e.message}") from e
        except anthropic.NotFoundError as e:
            raise ProviderError(f"Unknown model '{model}': {e.message}") from e
        except anthropic.BadRequestError as e:
            raise ProviderError(f"Bad request: {e.message}") from e
        except anthropic.RateLimitError as e:
            raise ProviderError("Rate limited by Anthropic", retryable=True) from e
        except anthropic.APIStatusError as e:
            raise ProviderError(f"Anthropic API error {e.status_code}: {e.message}",
                                retryable=e.status_code >= 500) from e
        except anthropic.APIConnectionError as e:
            raise ProviderError("Could not reach the Anthropic API", retryable=True) from e

        if message.stop_reason == "refusal":
            details = getattr(message, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            raise RefusalError(f"Claude declined the request (category: {category or 'unknown'})")

        text = "".join(block.text for block in message.content if block.type == "text")
        u = message.usage
        usage = Usage(
            input_tokens=u.input_tokens + (u.cache_creation_input_tokens or 0) + (u.cache_read_input_tokens or 0),
            output_tokens=u.output_tokens,
            cost_usd=anthropic_cost(message.model, u),
        )
        return LLMResponse(
            text=text,
            stop_reason=message.stop_reason or "",
            usage=usage,
            model=f"anthropic:{message.model}",
            native_assistant=message.content,
        )

    async def _stream(self, params: dict[str, Any]) -> Any:
        # Streaming avoids HTTP timeouts on long outputs (design models, code).
        async with self._client.beta.messages.stream(**params) as stream:
            return await stream.get_final_message()


def _to_native(message: dict[str, Any]) -> dict[str, Any]:
    native = message.get("native")
    if native and native[0] == "anthropic":
        return {"role": message["role"], "content": native[1]}
    return {"role": message["role"], "content": message["content"]}
