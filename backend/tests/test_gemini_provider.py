"""The Gemini adapter, tested against a fake SDK client (no API key or network needed)."""

from datetime import date
from types import SimpleNamespace

import pytest
from google.genai import errors
from pydantic import BaseModel

from wingman.agents.coordinator import RouteDecision
from wingman.config import AgentModelConfig, load_settings
from wingman.llm import LLMRouter, LLMUnavailableError
from wingman.llm.base import LLMRequest, LLMResponse, ProviderError, RefusalError, Usage
from wingman.llm.gemini_provider import GeminiProvider
from wingman.llm.mock_provider import MockProvider
from wingman.llm.pricing import gemini_cost
from wingman.llm.schema import strict_schema
from wingman.models.design import DesignModel, DesignRevision
from wingman.models.requirements import ClarificationRound, RequirementsDoc, RequirementsRevision
from wingman.models.review import LLMReview


def reply(text='{"ok": true}', finish="STOP", prompt=1000, out=400, thoughts=100, block=None, model_version=None):
    candidate = SimpleNamespace(
        finish_reason=SimpleNamespace(name=finish),
        content=SimpleNamespace(parts=[
            SimpleNamespace(text="hidden reasoning", thought=True),
            SimpleNamespace(text=text, thought=None),
        ]),
    )
    meta = SimpleNamespace(prompt_token_count=prompt, candidates_token_count=out, thoughts_token_count=thoughts)
    return SimpleNamespace(
        candidates=[candidate] if block is None else [], usage_metadata=meta, model_version=model_version,
        prompt_feedback=SimpleNamespace(block_reason=SimpleNamespace(name=block)) if block else None,
    )


def api_error(cls, code, message, status="ERROR"):
    return cls(code, {"error": {"code": code, "message": message, "status": status}}, None)


class FakeClient:
    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls: list[dict] = []
        self.aio = SimpleNamespace(models=SimpleNamespace(generate_content=self.generate_content))

    async def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def provider_with(*outcomes) -> tuple[GeminiProvider, FakeClient]:
    provider = GeminiProvider(api_key="test-key")
    client = FakeClient(*outcomes)
    provider._client = client
    return provider, client


SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"],
          "additionalProperties": False}


def request(**overrides) -> LLMRequest:
    values = dict(system="You are a test.", messages=[{"role": "user", "content": "hi"}], task="t",
                  json_schema=SCHEMA, effort="high", max_tokens=5000)
    values.update(overrides)
    return LLMRequest(**values)


# --- initialisation and configuration -------------------------------------------------------

async def test_missing_key_is_reported_not_crashing():
    provider = GeminiProvider(api_key=None)
    ok, detail = await provider.status()
    assert not ok and "GEMINI_API_KEY" in detail
    with pytest.raises(ProviderError, match="GEMINI_API_KEY"):
        await provider.complete("gemini-3.5-flash-lite", request())


async def test_configured_key_makes_provider_available():
    assert (await GeminiProvider(api_key="k").status())[0] is True


def test_key_is_read_from_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "from-env")
    assert load_settings(tmp_path / "none.env").gemini_api_key == "from-env"
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert load_settings(tmp_path / "none.env").gemini_api_key is None


# --- request construction -------------------------------------------------------------------

async def test_structured_request_shape():
    provider, client = provider_with(reply())
    await provider.complete("gemini-3.5-flash-lite", request())
    call = client.calls[0]
    config = call["config"]
    assert call["model"] == "gemini-3.5-flash-lite"
    assert config.system_instruction == "You are a test."
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == SCHEMA
    assert config.max_output_tokens == 5000
    assert config.thinking_config.thinking_level.name == "HIGH"
    assert call["contents"][0].role == "user" and call["contents"][0].parts[0].text == "hi"


async def test_text_request_has_no_schema_and_roles_are_mapped():
    provider, client = provider_with(reply(text="hello"))
    response = await provider.complete("gemini-2.5-flash", request(json_schema=None, effort="high", messages=[
        {"role": "user", "content": "q"},
        {"role": "assistant", "content": "a", "native": ("anthropic", [])},
        {"role": "user", "content": "q2"},
    ]))
    config = client.calls[0]["config"]
    assert response.text == "hello"
    assert config.response_mime_type is None and config.response_json_schema is None
    assert config.thinking_config is None  # 2.5 keeps its default thinking budget
    assert [c.role for c in client.calls[0]["contents"]] == ["user", "model", "user"]
    assert client.calls[0]["contents"][1].parts[0].text == "a"


# --- response parsing and usage ---------------------------------------------------------------

async def test_response_parsing_skips_thought_parts_and_extracts_usage():
    provider, _ = provider_with(reply(model_version="gemini-3.5-flash-lite-001"))
    response = await provider.complete("gemini-3.5-flash-lite", request())
    assert response.text == '{"ok": true}'
    assert response.stop_reason == "end_turn"
    assert response.model == "gemini:gemini-3.5-flash-lite-001"
    assert response.usage.input_tokens == 1000
    assert response.usage.output_tokens == 500  # candidates + thinking tokens
    assert response.usage.cost_usd == pytest.approx((1000 * 0.30 + 500 * 2.50) / 1e6)
    assert response.usage.cost_known


async def test_unknown_model_price_is_flagged_not_invented():
    provider, _ = provider_with(reply())
    response = await provider.complete("gemini-9-imaginary", request())
    assert response.usage.cost_usd == 0.0 and not response.usage.cost_known
    assert response.usage.input_tokens == 1000


def test_price_tiers_and_promotions():
    assert gemini_cost("gemini-3.1-pro-preview", 100_000, 1000) == pytest.approx((100_000 * 2 + 1000 * 12) / 1e6)
    assert gemini_cost("gemini-3.1-pro-preview", 300_000, 1000) == pytest.approx((300_000 * 4 + 1000 * 18) / 1e6)
    assert gemini_cost("gemini-3.6-flash", 1_000_000, 0, today=date(2026, 12, 31)) == pytest.approx(0.75)
    assert gemini_cost("gemini-3.6-flash", 1_000_000, 0, today=date(2027, 1, 1)) == pytest.approx(1.50)
    assert gemini_cost("models/gemini-2.5-flash-lite", 1_000_000, 0) == pytest.approx(0.10)
    assert gemini_cost("nope", 1, 1) is None


def test_usage_add_propagates_unknown_cost():
    total = Usage(1, 1, 0.5)
    total.add(Usage(1, 1, 0.0, cost_known=False))
    assert not total.cost_known and total.cost_usd == 0.5


async def test_truncated_reply_reports_max_tokens_so_the_router_can_expand():
    provider, _ = provider_with(reply(text='{"ok": tr', finish="MAX_TOKENS"))
    assert (await provider.complete("gemini-3.5-flash-lite", request())).stop_reason == "max_tokens"


async def test_empty_reply_is_a_retryable_error():
    provider, _ = provider_with(reply(text=""))
    with pytest.raises(ProviderError, match="empty") as info:
        await provider.complete("gemini-3.5-flash-lite", request())
    assert info.value.retryable


@pytest.mark.parametrize("kwargs", [{"finish": "SAFETY"}, {"finish": "PROHIBITED_CONTENT"},
                                    {"block": "PROHIBITED_CONTENT"}])
async def test_blocked_responses_raise_refusal(kwargs):
    provider, _ = provider_with(reply(**kwargs))
    with pytest.raises(RefusalError):
        await provider.complete("gemini-3.5-flash-lite", request())


async def test_unexpected_finish_reason():
    provider, _ = provider_with(reply(finish="OTHER"))
    with pytest.raises(ProviderError, match="OTHER"):
        await provider.complete("gemini-3.5-flash-lite", request())


# --- errors -------------------------------------------------------------------------------------

@pytest.mark.parametrize("error, retryable, text", [
    (api_error(errors.ClientError, 429, "quota", "RESOURCE_EXHAUSTED"), True, "Rate limited"),
    (api_error(errors.ServerError, 503, "overloaded", "UNAVAILABLE"), True, "503"),
    (api_error(errors.ClientError, 403, "denied", "PERMISSION_DENIED"), False, "API key"),
    (api_error(errors.ClientError, 400, "API key not valid. Please pass a valid API key.", "INVALID_ARGUMENT"),
     False, "API key"),
    (api_error(errors.ClientError, 404, "model not found", "NOT_FOUND"), False, "Unknown Gemini model"),
    (api_error(errors.ClientError, 400, "bad contents", "INVALID_ARGUMENT"), False, "rejected the request"),
    (ConnectionError("down"), True, "Could not reach"),
    (TimeoutError(), True, "Could not reach"),
])
async def test_error_mapping(error, retryable, text):
    provider, _ = provider_with(error, error)
    with pytest.raises(ProviderError, match=text) as info:
        await provider.complete("gemini-3.5-flash-lite", request(json_schema=None, effort=None))
    assert info.value.retryable is retryable


async def test_invalid_key_error_does_not_trigger_schema_fallback():
    invalid = api_error(errors.ClientError, 400, "API key not valid", "INVALID_ARGUMENT")
    provider, client = provider_with(invalid)
    with pytest.raises(ProviderError, match="API key"):
        await provider.complete("gemini-3.5-flash-lite", request())
    assert len(client.calls) == 1


async def test_rejected_schema_falls_back_to_prompted_json():
    too_complex = api_error(errors.ClientError, 400, "schema produces too many states", "INVALID_ARGUMENT")
    provider, client = provider_with(too_complex, reply())
    response = await provider.complete("gemini-2.5-flash", request(effort=None))
    retry = client.calls[1]["config"]
    assert retry.response_json_schema is None and retry.response_mime_type == "application/json"
    assert "<schema>" in retry.system_instruction
    assert response.text == '{"ok": true}'


async def test_rejected_thinking_level_is_dropped_then_schema_still_used():
    bad = api_error(errors.ClientError, 400, "Thinking level HIGH is not supported for this model",
                    "INVALID_ARGUMENT")
    provider, client = provider_with(bad, reply())
    await provider.complete("gemini-3.5-flash-lite", request())
    retry = client.calls[1]["config"]
    assert retry.thinking_config is None and retry.response_json_schema == SCHEMA


# --- schema compatibility -----------------------------------------------------------------------

# Keywords Gemini documents as supported for structured output.
SUPPORTED = {"type", "properties", "required", "additionalProperties", "items", "enum", "anyOf", "description",
             "const"}


def _keywords(node, found=None):
    found = set() if found is None else found
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "properties":  # property names are not keywords
                found.add(key)
                for sub in value.values():
                    _keywords(sub, found)
            else:
                found.add(key)
                _keywords(value, found)
    elif isinstance(node, list):
        for item in node:
            _keywords(item, found)
    return found


@pytest.mark.parametrize("model", [
    RequirementsDoc, RequirementsRevision, DesignModel, DesignRevision, ClarificationRound, RouteDecision, LLMReview,
])
def test_wingman_schemas_only_use_keywords_gemini_supports(model):
    schema = strict_schema(model)
    assert _keywords(schema) <= SUPPORTED, _keywords(schema) - SUPPORTED
    assert "$ref" not in str(schema) and "$defs" not in str(schema)


async def test_design_model_schema_is_sent_unchanged_and_pydantic_stays_the_authority():
    sent = strict_schema(DesignModel)
    provider, client = provider_with(reply(text="{}"))
    response = await provider.complete("gemini-3.5-flash-lite", request(json_schema=sent))
    assert client.calls[0]["config"].response_json_schema == sent
    with pytest.raises(ValueError):
        DesignModel.model_validate_json(response.text)  # the SDK/server enforcement is not trusted blindly


# --- router integration ---------------------------------------------------------------------------

class Point(BaseModel):
    x: int
    y: int


class ScriptedMock:
    name = "mock"

    async def status(self):
        return True, "ok"

    async def complete(self, model, request):
        return LLMResponse(text='{"x": 3, "y": 4}', stop_reason="end_turn", usage=Usage(), model="mock:x")


def router_with(settings, chain, gemini_outcomes, extra=None):
    settings.force_mock = False
    settings.default_agent = AgentModelConfig(chain=chain)
    provider, client = provider_with(*gemini_outcomes)
    return LLMRouter(settings, providers={"gemini": provider, **(extra or {})}), client


async def ask(router, **kw):
    return await router.complete(agent="analyst", task="t", system="s",
                                 messages=[{"role": "user", "content": "hi"}], schema=Point, **kw)


async def test_router_validates_and_repairs_gemini_output(settings):
    router, client = router_with(settings, ["gemini:gemini-3.5-flash-lite"],
                                 [reply(text='{"x": 1}'), reply(text='{"x": 1, "y": 2}')])
    events = []
    result = await ask(router, on_event=events.append)
    assert result.value == Point(x=1, y=2) and result.attempts == 2
    assert result.model.startswith("gemini:")
    repair = client.calls[1]["contents"]
    assert [c.role for c in repair] == ["user", "model", "user"]
    assert "schema" in repair[-1].parts[0].text
    assert result.usage.input_tokens == 2000  # both attempts are billed
    assert all(e["cost_known"] for e in events)


async def test_router_doubles_budget_after_truncation(settings):
    router, client = router_with(settings, ["gemini:gemini-3.5-flash-lite"],
                                 [reply(text='{"x": 1,', finish="MAX_TOKENS"), reply(text='{"x": 1, "y": 2}')])
    assert (await ask(router)).value.y == 2
    assert client.calls[1]["config"].max_output_tokens == 2 * client.calls[0]["config"].max_output_tokens


async def test_router_retries_rate_limit_then_succeeds(settings, monkeypatch):
    async def no_sleep(_):
        pass

    monkeypatch.setattr("wingman.llm.router.asyncio.sleep", no_sleep)
    limited = api_error(errors.ClientError, 429, "quota", "RESOURCE_EXHAUSTED")
    router, client = router_with(settings, ["gemini:m"], [limited, reply(text='{"x": 1, "y": 2}')])
    assert (await ask(router)).value.x == 1 and len(client.calls) == 2


async def test_router_falls_back_after_auth_failure(settings):
    denied = api_error(errors.ClientError, 403, "denied", "PERMISSION_DENIED")
    router, _ = router_with(settings, ["gemini:m", "mock:fixtures"], [denied], extra={"mock": ScriptedMock()})
    result = await ask(router)
    assert result.model == "mock:x" and result.value == Point(x=3, y=4)


async def test_missing_key_gives_a_clear_error_or_falls_through(settings):
    settings.force_mock = False
    settings.default_agent = AgentModelConfig(chain=["gemini:m"])
    router = LLMRouter(settings, providers={"gemini": GeminiProvider(None)})
    with pytest.raises(LLMUnavailableError, match="GEMINI_API_KEY"):
        await ask(router)
    settings.default_agent = AgentModelConfig(chain=["gemini:m", "mock:fixtures"])
    router = LLMRouter(settings, providers={"gemini": GeminiProvider(None), "mock": ScriptedMock()})
    assert (await ask(router)).model == "mock:x"


def test_default_router_registers_gemini_and_keeps_other_providers(settings):
    router = LLMRouter(settings)
    assert {"anthropic", "openrouter", "ollama", "mock", "gemini"} <= set(router.providers)
    assert isinstance(router.providers["mock"], MockProvider)
