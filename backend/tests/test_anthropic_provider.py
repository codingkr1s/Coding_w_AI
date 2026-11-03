"""The Claude adapter, tested against a fake SDK client (no API key or network needed)."""

from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from wingman.llm.anthropic_provider import AnthropicProvider
from wingman.llm.base import LLMRequest, RefusalError


def fake_message(text='{"ok": true}', stop_reason="end_turn", model="claude-opus-5-5"):
    usage = SimpleNamespace(input_tokens=1000, output_tokens=500,
                            cache_creation_input_tokens=0, cache_read_input_tokens=2000)
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        stop_reason=stop_reason, stop_details=SimpleNamespace(category="cyber"), usage=usage, model=model,
    )


class FakeStream:
    def __init__(self, outcome):
        self.outcome = outcome

    async def __aenter__(self):
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self

    async def __aexit__(self, *exc):
        return False

    async def get_final_message(self):
        return self.outcome


class FakeClient:
    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self.stream))

    def stream(self, **params):
        self.calls.append(params)
        return FakeStream(self.outcomes.pop(0))


def provider_with(*outcomes) -> tuple[AnthropicProvider, FakeClient]:
    provider = AnthropicProvider(api_key="test-key")
    client = FakeClient(*outcomes)
    provider._client = client
    return provider, client


def request(**overrides) -> LLMRequest:
    values = dict(system="You are a test.", messages=[{"role": "user", "content": "hi"}], task="t",
                  json_schema={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
                  effort="high")
    values.update(overrides)
    return LLMRequest(**values)


async def test_request_shape_and_usage():
    provider, client = provider_with(fake_message())
    response = await provider.complete("claude-opus-5-5", request())

    params = client.calls[0]
    assert params["output_config"]["effort"] == "high"
    assert params["output_config"]["format"]["type"] == "json_schema"
    assert params["betas"] == ["server-side-fallback-2026-07-01"] and params["fallbacks"] == "default"
    assert params["cache_control"] == {"type": "ephemeral"}
    assert "temperature" not in params and "thinking" not in params

    assert response.text == '{"ok": true}'  # thinking blocks are skipped
    assert response.model == "anthropic:claude-opus-5-5"
    assert response.usage.input_tokens == 3000
    # (1000 + 2000 * 0.1) * $4/M + 500 * $20/M
    assert response.usage.cost_usd == pytest.approx((1000 + 200) * 4 / 1e6 + 500 * 20 / 1e6)


async def test_rejected_schema_falls_back_to_prompted_json():
    rejected = anthropic.BadRequestError(
        "schema too complex",
        response=httpx2.Response(400, request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages")),
        body=None,
    )
    provider, client = provider_with(rejected, fake_message())
    await provider.complete("claude-opus-5-5", request())
    retry = client.calls[1]
    assert "format" not in retry.get("output_config", {})
    assert "<schema>" in retry["system"]


async def test_refusal_raises():
    provider, _ = provider_with(fake_message(stop_reason="refusal"))
    with pytest.raises(RefusalError, match="cyber"):
        await provider.complete("claude-opus-5-5", request())


async def test_haiku_gets_no_server_side_fallback():
    provider, client = provider_with(fake_message(model="claude-haiku-5-5"))
    await provider.complete("claude-haiku-5-5", request(json_schema=None, effort=None))
    params = client.calls[0]
    assert "fallbacks" not in params and "betas" not in params and "output_config" not in params


async def test_thinking_blocks_are_replayed_unchanged():
    provider, client = provider_with(fake_message())
    native = [SimpleNamespace(type="thinking", thinking="", signature="sig"), SimpleNamespace(type="text", text="x")]
    await provider.complete("claude-opus-5-5", request(messages=[
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "x", "native": ("anthropic", native)},
        {"role": "user", "content": "fix it"},
    ]))
    assert client.calls[0]["messages"][1]["content"] is native
