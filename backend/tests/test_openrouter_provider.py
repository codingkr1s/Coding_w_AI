"""OpenRouter adapter (DeepSeek): request shape, response parsing, error classification, budget behaviour.

No network: every response is a recorded, sanitised shape served through httpx.MockTransport (no key, no ids).
"""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel

from wingman.config import AgentModelConfig
from wingman.llm import LLMRouter, ProviderQuotaError
from wingman.llm.base import LLMRequest, ProviderError, QuotaExhaustedError
from wingman.llm.openrouter_provider import OpenRouterProvider
from wingman.llm.schema import strict_schema

MODEL = "deepseek/deepseek-v4.1-flash-1017"
FAKE_KEY = "sk-or-test-not-a-real-key"


class Item(BaseModel):
    name: str
    count: int


def ok_body(content: str, finish="stop", cost=0.00012, prompt=120, completion=30):
    return {"id": "gen-x", "model": MODEL, "choices": [{"index": 0, "finish_reason": finish,
            "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion,
                      "cost": cost, "completion_tokens_details": {"reasoning_tokens": 10},
                      "prompt_tokens_details": {"cached_tokens": 0}}}


def provider_with(*responses, seen=None):
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        status, body, headers = queue.pop(0)
        return httpx.Response(status, json=body, headers=headers or {})

    return OpenRouterProvider(FAKE_KEY, transport=httpx.MockTransport(handler))


def request(schema=True, effort="medium"):
    return LLMRequest(system="sys", messages=[{"role": "user", "content": "hi"}], task="t",
                      json_schema=strict_schema(Item) if schema else None, schema_name="Item", max_tokens=2000, effort=effort)


async def test_request_uses_the_exact_model_structured_output_and_reasoning():
    seen = []
    p = provider_with((200, ok_body('{"name":"a","count":1}'), None), seen=seen)
    response = await p.complete(MODEL, request())
    body = json.loads(seen[0].content)
    assert body["model"] == MODEL and "models" not in body                     # no fallback list, no auto router
    assert body["response_format"]["type"] == "json_schema" and body["response_format"]["json_schema"]["strict"] is True
    assert body["provider"] == {"require_parameters": True}
    assert body["reasoning"] == {"effort": "low", "exclude": True}            # medium -> low
    assert "usage" not in body                                                 # deprecated parameter
    assert seen[0].headers["authorization"] == f"Bearer {FAKE_KEY}" and FAKE_KEY not in seen[0].content.decode()
    assert seen[0].url == httpx.URL("https://openrouter.ai/api/v1/chat/completions")
    assert response.usage.cost_usd == pytest.approx(0.00012) and response.usage.cost_known
    assert response.usage.input_tokens == 120 and response.usage.output_tokens == 30
    assert response.model == f"openrouter:{MODEL}" and response.stop_reason == "end_turn"


async def test_effort_none_disables_reasoning_and_text_tasks_send_no_schema():
    seen = []
    p = provider_with((200, ok_body("plain"), None), seen=seen)
    await p.complete(MODEL, request(schema=False, effort="none"))
    body = json.loads(seen[0].content)
    assert body["reasoning"] == {"enabled": False} and "response_format" not in body and "provider" not in body


async def test_truncated_output_is_reported_as_max_tokens():
    p = provider_with((200, ok_body('{"name":"a"', finish="length"), None))
    assert (await p.complete(MODEL, request())).stop_reason == "max_tokens"


async def test_unsupported_response_format_falls_back_once_and_is_remembered():
    seen = []
    p = provider_with((400, {"error": {"code": 400, "message": "response_format json_schema is not supported"}}, None),
                      (200, ok_body('{"name":"a","count":1}'), None),
                      (200, ok_body('{"name":"b","count":2}'), None), seen=seen)
    await p.complete(MODEL, request())
    await p.complete(MODEL, request())
    bodies = [json.loads(r.content) for r in seen]
    assert "response_format" in bodies[0] and "response_format" not in bodies[1] and "response_format" not in bodies[2]
    assert "<schema>" in bodies[2]["messages"][0]["content"]                   # schema still travels in the prompt


@pytest.mark.parametrize("status,meta,expected", [
    (402, {"error_type": "payment_required"}, QuotaExhaustedError),
    (403, {"limit_source": "openrouter_workspace_budget", "resets_at": "2026-11-22T00:00:00.000Z"}, QuotaExhaustedError),
    (403, {"limit_source": "openrouter_key_limit"}, QuotaExhaustedError),
    (401, {}, ProviderError),
    (404, {}, ProviderError),
])
async def test_permanent_errors_are_not_retryable(status, meta, expected):
    p = provider_with((status, {"error": {"code": status, "message": "nope", "metadata": meta}}, None))
    with pytest.raises(expected) as info:
        await p.complete(MODEL, request())
    assert not info.value.retryable
    assert FAKE_KEY not in str(info.value)
    if meta.get("resets_at"):
        assert info.value.resets_at == meta["resets_at"] and "resets at" in str(info.value)


@pytest.mark.parametrize("status", [408, 429, 502, 503])
async def test_transient_errors_are_retryable_and_carry_retry_after(status):
    p = provider_with((status, {"error": {"code": status, "message": "busy"}}, {"Retry-After": "7"}))
    with pytest.raises(ProviderError) as info:
        await p.complete(MODEL, request())
    assert info.value.retryable and info.value.retry_after == 7
    assert not isinstance(info.value, QuotaExhaustedError)


async def test_in_flight_402_with_retry_after_is_transient_not_a_budget_stop():
    body = {"error": {"code": 402, "message": "in flight", "metadata": {"reason": "in_flight_budget_exhausted"}}}
    p = provider_with((402, body, {"Retry-After": "3"}))
    with pytest.raises(ProviderError) as info:
        await p.complete(MODEL, request())
    assert info.value.retryable and not isinstance(info.value, QuotaExhaustedError)


async def test_errors_inside_a_200_body_are_errors():
    p = provider_with((200, {"error": {"code": 502, "message": "upstream died"}}, None))
    with pytest.raises(ProviderError) as info:
        await p.complete(MODEL, request())
    assert info.value.retryable
    bad_choice = {"choices": [{"finish_reason": "error", "error": {"code": 502, "message": "mid-stream"}, "message": {"content": "{"}}]}
    with pytest.raises(ProviderError):
        await provider_with((200, bad_choice, None)).complete(MODEL, request())


async def test_key_info_reads_the_daily_budget_without_inference():
    data = {"data": {"limit": None, "usage_daily": 0, "effective_budget": {"limit_usd": 10, "remaining_usd": 9.5,
            "spend_usd": 0.5, "reset_interval": "daily", "resets_at": "2026-11-22T00:00:00.000Z"}}}
    seen = []
    p = provider_with((200, data, None), seen=seen)
    info = await p.key_info()
    assert seen[0].method == "GET" and seen[0].url.path.endswith("/key")
    assert info == {"limit_usd": 10, "remaining_usd": 9.5, "spent_today_usd": 0.5, "reset_interval": "daily",
                    "resets_at": "2026-11-22T00:00:00.000Z"}


# --- through the router -----------------------------------------------------------------------------------

def router_with(settings, provider):
    settings.force_mock = False
    settings.default_agent = AgentModelConfig(chain=[f"openrouter:{MODEL}"], effort="medium")
    return LLMRouter(settings, providers={"openrouter": provider})


async def test_budget_exhaustion_stops_immediately_without_retry_or_fallback(settings):
    seen = []
    p = provider_with((402, {"error": {"code": 402, "message": "insufficient credits", "metadata": {"error_type": "payment_required"}}}, None), seen=seen)
    router = router_with(settings, p)
    with pytest.raises(ProviderQuotaError) as info:
        await router.complete(agent="analyst", task="t", system="s", messages=[{"role": "user", "content": "x"}], schema=Item)
    assert len(seen) == 1                                                      # no retry, no second model
    assert "Nothing was applied" in str(info.value)


async def test_schema_repair_is_bounded_to_three_requests(settings):
    seen = []
    bad = (200, ok_body('{"name": 5}'), None)
    p = provider_with(bad, bad, bad, seen=seen)
    router = router_with(settings, p)
    from wingman.llm import LLMUnavailableError
    with pytest.raises(LLMUnavailableError) as info:
        await router.complete(agent="analyst", task="t", system="s", messages=[{"role": "user", "content": "x"}], schema=Item)
    assert len(seen) == 3 and "no valid Item after 3 attempts" in str(info.value)


async def test_a_repaired_reply_is_accepted_on_the_second_request(settings):
    seen = []
    p = provider_with((200, ok_body('{"name": "a"}'), None), (200, ok_body('{"name": "a", "count": 2}'), None), seen=seen)
    router = router_with(settings, p)
    result = await router.complete(agent="analyst", task="t", system="s", messages=[{"role": "user", "content": "x"}], schema=Item)
    assert result.value == Item(name="a", count=2) and result.attempts == 2
    second = json.loads(seen[1].content)["messages"]
    assert "did not match the required JSON schema" in second[-1]["content"]   # the validation error is fed back
