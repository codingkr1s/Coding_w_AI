import pytest
from pydantic import BaseModel

from wingman.config import AgentModelConfig
from wingman.llm import LLMRouter, LLMUnavailableError
from wingman.llm.base import LLMRequest, LLMResponse, ProviderError, Usage


class Point(BaseModel):
    x: int
    y: int


class Scripted:
    """Provider that replays a list of replies (or raises ProviderErrors)."""

    def __init__(self, name, replies, available=True):
        self.name = name
        self.replies = list(replies)
        self.available = available
        self.requests: list[LLMRequest] = []

    async def status(self):
        return self.available, "scripted"

    async def complete(self, model, request):
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return LLMResponse(text=reply, stop_reason="end_turn", usage=Usage(10, 5, 0.001), model=f"{self.name}:{model}")


def make_router(settings, chain, **providers):
    settings.force_mock = False
    settings.default_agent = AgentModelConfig(chain=chain)
    return LLMRouter(settings, providers=providers)


async def test_validates_structured_output(settings):
    primary = Scripted("a", ['{"x": 1, "y": 2}'])
    router = make_router(settings, ["a:m"], a=primary)
    result = await router.complete(agent="analyst", task="t", system="s",
                                   messages=[{"role": "user", "content": "hi"}], schema=Point)
    assert result.value == Point(x=1, y=2)
    assert result.model == "a:m"


async def test_repairs_invalid_json_with_feedback(settings):
    primary = Scripted("a", ['{"x": 1}', '{"x": 1, "y": 2}'])
    router = make_router(settings, ["a:m"], a=primary)
    result = await router.complete(agent="analyst", task="t", system="s",
                                   messages=[{"role": "user", "content": "hi"}], schema=Point)
    assert result.value.y == 2 and result.attempts == 2
    repair_turn = primary.requests[1].messages[-1]["content"]
    assert "y" in repair_turn and "schema" in repair_turn
    assert result.usage.input_tokens == 20  # both attempts are billed


async def test_falls_back_to_next_model(settings):
    events = []
    failing = Scripted("a", [ProviderError("boom")])
    backup = Scripted("b", ['{"x": 3, "y": 4}'])
    router = make_router(settings, ["a:m", "b:n"], a=failing, b=backup)
    result = await router.complete(agent="analyst", task="t", system="s",
                                   messages=[{"role": "user", "content": "hi"}], schema=Point,
                                   on_event=events.append)
    assert result.model == "b:n"
    assert [e["status"] for e in events] == ["failed", "ok"]


async def test_skips_unavailable_providers_and_explains(settings):
    router = make_router(settings, ["a:m", "zzz:x"], a=Scripted("a", [], available=False))
    with pytest.raises(LLMUnavailableError) as info:
        await router.complete(agent="analyst", task="t", system="s", messages=[{"role": "user", "content": "x"}])
    assert "scripted" in str(info.value) and "unknown provider" in str(info.value)


async def test_free_text_reply(settings):
    router = make_router(settings, ["a:m"], a=Scripted("a", ["hello"]))
    result = await router.complete(agent="analyst", task="t", system="s", messages=[{"role": "user", "content": "x"}])
    assert result.value == "hello"
