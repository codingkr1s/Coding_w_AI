"""Scenario 19: an explicitly authorised fallback model (mock providers only, no real Gemini/DeepSeek call)."""

from __future__ import annotations

import pytest

from wingman.failures import classify_failure
from wingman.llm import BudgetExceededError, BudgetLimits, CallScope, LLMCache, LLMUnavailableError, OperationState
from wingman.llm import ProjectTotals, ProviderQuotaError
from wingman.llm import router as router_module
from wingman.llm.base import ProviderError, QuotaExhaustedError, RefusalError
from wingman.llm.fallback import FallbackConfig, FallbackConsentRequired, FallbackGrant, eligible_reason

from test_router import Point, Scripted, make_router

MSG = [{"role": "user", "content": "hi"}]
FB = FallbackConfig(model="g:flash", context_tokens=100_000, max_output_tokens=32_000)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    async def instant(_):
        return None
    monkeypatch.setattr(router_module.asyncio, "sleep", instant)


def scope(policy="auto", consented=False, cfg=FB, limits=None, cache=None, used=None, totals=None):
    return CallScope(limits=limits or BudgetLimits(), operation=OperationState("op1", "test"),
                     totals=totals or (lambda: ProjectTotals(0, 0, 0.0)), cache=cache,
                     fallback=FallbackGrant(config=cfg, policy=policy, consented=consented,
                                            on_used=(used.append if used is not None else None)))


async def complete(router, sc, events=None, schema=Point, max_tokens=16000):
    return await router.complete(agent="engineer", task="t", system="s", messages=MSG, schema=schema, scope=sc,
                                 max_tokens=max_tokens, on_event=(events.append if events is not None else None))


def outage():
    return ProviderError("provider temporarily unavailable (503)", retryable=True)


async def test_primary_succeeds_no_fallback(settings):
    gem = Scripted("g", ['{"x": 9, "y": 9}'])
    router = make_router(settings, ["a:m"], a=Scripted("a", ['{"x": 1, "y": 2}']), g=gem)
    result = await complete(router, scope("auto"))
    assert result.model == "a:m" and gem.requests == []


async def test_disabled_policy_never_switches(settings):
    gem = Scripted("g", ['{"x": 9, "y": 9}'])
    router = make_router(settings, ["a:m"], a=Scripted("a", [outage()] * 3), g=gem)
    with pytest.raises(LLMUnavailableError) as info:
        await complete(router, scope("disabled"))
    assert not isinstance(info.value, FallbackConsentRequired) and gem.requests == []


async def test_ask_policy_stops_with_an_offer_and_a_classified_failure(settings):
    gem = Scripted("g", ['{"x": 9, "y": 9}'])
    events = []
    router = make_router(settings, ["a:m"], a=Scripted("a", [outage()] * 3), g=gem)
    with pytest.raises(FallbackConsentRequired) as info:
        await complete(router, scope("ask"), events)
    assert gem.requests == [] and info.value.offer["model"] == "g:flash"
    assert info.value.offer["reason"] == "provider_unavailable"
    assert events[-1]["status"] == "fallback_offered"
    failure = classify_failure(info.value, "generating code", "code")
    assert failure["category"] == "fallback_offer" and failure["offer"]["model"] == "g:flash" and failure["retry"]


async def test_consent_or_auto_uses_the_fallback_with_attribution(settings):
    used, events = [], []
    gem = Scripted("g", ['{"x": 9, "y": 9}'])
    router = make_router(settings, ["a:m"], a=Scripted("a", [outage()] * 3), g=gem)
    result = await complete(router, scope("ask", consented=True, used=used), events)
    assert result.model == "g:flash" and result.value == Point(x=9, y=9)
    ok = [e for e in events if e["status"] == "ok"]
    assert ok and ok[0]["fallback_from"] == "a:m" and ok[0]["fallback_reason"] == "provider_unavailable"
    assert ok[0]["input_tokens"] == 10 and ok[0]["cost_usd"] == 0.001
    assert [e["status"] for e in events][-2:] == ["fallback_started", "ok"]
    assert used == [{"model": "g:flash", "reason": "provider_unavailable", "agent": "engineer", "task": "t"}]


async def test_fallback_answer_is_validated_with_the_same_schema(settings):
    gem = Scripted("g", ['{"x": 1}', '{"x": 1}', '{"x": 1}'])
    router = make_router(settings, ["a:m"], a=Scripted("a", [outage()] * 3), g=gem)
    # The fallback's answer is validated with the same schema. Its failure is reported like the primary's (an
    # LLMUnavailableError the job can classify), not as a raw ProviderError (quality audit QA-27).
    with pytest.raises(LLMUnavailableError, match="no valid Point"):
        await complete(router, scope("auto"))


@pytest.mark.parametrize("error", [
    QuotaExhaustedError("daily budget of the key reached"),
    ProviderError("OpenRouter refused the key (401)"),
    ProviderError("OpenRouter does not serve this model"),
    RefusalError("declined by the safety classifier"),
    ProviderError("bad request: invalid input"),
])
async def test_never_for_spending_limit_auth_config_refusal_or_input(settings, error):
    gem = Scripted("g", ['{"x": 9, "y": 9}'])
    router = make_router(settings, ["a:m"], a=Scripted("a", [error]), g=gem)
    with pytest.raises((LLMUnavailableError, ProviderQuotaError)) as info:
        await complete(router, scope("auto"))
    assert not isinstance(info.value, FallbackConsentRequired) and gem.requests == []


async def test_never_to_bypass_wingmans_budget(settings):
    gem = Scripted("g", ['{"x": 9, "y": 9}'])
    router = make_router(settings, ["a:m"], a=Scripted("a", ['{"x": 1, "y": 2}']), g=gem)
    limited = scope("auto", limits=BudgetLimits(max_calls_per_project=1), totals=lambda: ProjectTotals(1, 0, 0.0))
    with pytest.raises(BudgetExceededError):
        await complete(router, limited)
    assert gem.requests == []


async def test_fallback_calls_count_against_the_same_budget(settings):
    calls = {"n": 0}
    gem = Scripted("g", ['{"x": 9, "y": 9}'])
    router = make_router(settings, ["a:m"], a=Scripted("a", [outage()] * 3), g=gem)
    sc = scope("auto", limits=BudgetLimits(max_calls_per_operation=3))
    with pytest.raises(BudgetExceededError):    # the 3 primary attempts used the operation's budget
        await complete(router, sc)
    assert gem.requests == [] and calls["n"] == 0


async def test_rate_limit_only_with_a_separate_provider(settings):
    rate = ProviderError("rate limit (429)", retryable=True)
    assert eligible_reason(rate, ["a:m"], FB) == "rate_limited"
    assert eligible_reason(rate, ["g:pro"], FB) is None            # same provider/key: switching does not help


async def test_incompatible_fallback_is_rejected(settings):
    events = []
    small = FallbackConfig(model="g:tiny", structured=False)
    gem = Scripted("g", ['{"x": 9, "y": 9}'])
    router = make_router(settings, ["a:m"], a=Scripted("a", [outage()] * 3), g=gem)
    with pytest.raises(LLMUnavailableError, match="structured"):
        await complete(router, scope("auto", cfg=small), events)
    assert gem.requests == [] and events[-1]["status"] == "fallback_rejected"
    limited = FallbackConfig(model="g:tiny", max_output_tokens=8000)
    router = make_router(settings, ["a:m"], a=Scripted("a", [outage()] * 3), g=gem)
    with pytest.raises(LLMUnavailableError, match="output tokens"):
        await complete(router, scope("auto", cfg=limited))


async def test_fallback_answers_are_cached_under_the_fallback_identity(settings, tmp_path):
    cache = LLMCache(tmp_path / "cache")
    gem = Scripted("g", ['{"x": 9, "y": 9}'])
    router = make_router(settings, ["a:m"], a=Scripted("a", [outage()] * 3 + ['{"x": 1, "y": 2}']), g=gem)
    assert (await complete(router, scope("auto", cache=cache))).model == "g:flash"
    # the primary is back: its own cache key has no entry, so the primary answers (never the fallback's stored answer)
    result = await complete(router, scope("auto", cache=cache))
    assert result.model == "a:m" and result.value == Point(x=1, y=2)
    primary_key = LLMCache.key(agent="engineer", task="t", chain=["a:m"], effort=None, system="s", messages=MSG,
                               schema=router_module.strict_schema(Point))
    fallback_key = LLMCache.key(agent="engineer", task="t", chain=["g:flash"], effort=None, system="s", messages=MSG,
                                schema=router_module.strict_schema(Point))
    assert cache.get(fallback_key)["model"] == "g:flash" and cache.get(fallback_key)["fallback_from"] == "a:m"
    assert cache.get(primary_key)["model"] == "a:m"


# --- end to end: the job runner, the one-time consent, Activity attribution, and the API -------------------------

class Down:
    name = "down"

    def __init__(self):
        self.requests = 0

    async def status(self):
        return True, "scripted outage"

    async def complete(self, model, request):
        self.requests += 1
        raise ProviderError("provider temporarily unavailable (503)", retryable=True)


@pytest.fixture
def orch_fb(settings):
    from wingman.config import AgentModelConfig
    from wingman.llm import LLMRouter
    from wingman.llm.mock_provider import MockProvider
    from wingman.orchestrator import Orchestrator
    from wingman.store import EventBus, ProjectStore
    from wingman.tools.plantuml import PlantUMLRenderer
    settings.allow_unsandboxed = True
    router = LLMRouter(settings, providers={"mock": MockProvider(delay=0)})
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), router,
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))


async def test_ask_consent_once_then_the_step_completes_on_the_fallback(orch_fb, settings):
    from wingman.config import AgentModelConfig
    from test_workflow import project_with_design, run
    project = await project_with_design(orch_fb)                      # mock answers up to the design
    await run(orch_fb, project, lambda: orch_fb.approve(project.id, "design"))
    down = Down()
    orch_fb.router.providers["down"] = down
    settings.force_mock = False
    settings.default_agent, settings.agents = AgentModelConfig(chain=["down:m"]), {}
    settings.fallback = FallbackConfig(model="mock:fixtures", context_tokens=10_000_000, max_output_tokens=64_000)
    meta = project.meta()
    meta.fallback_policy = "ask"
    project.save_meta(meta)

    await run(orch_fb, project, lambda: orch_fb.generate_code(project.id))
    meta = project.meta()
    assert meta.last_failure["category"] == "fallback_offer" and meta.last_failure["offer"]["model"] == "mock:fixtures"
    assert not project.exists("code") and down.requests >= 1

    from fastapi.testclient import TestClient
    from wingman.api import create_app
    client = TestClient(create_app(settings, orch_fb.router))
    view = client.get(f"/api/projects/{project.id}/fallback").json()
    assert view["policy"] == "ask" and view["configured"]["model"] == "mock:fixtures"
    assert client.post(f"/api/projects/{project.id}/fallback/consent", json={"model": "other:x"}).status_code == 422
    assert client.post(f"/api/projects/{project.id}/fallback/consent", json={"model": "mock:fixtures"}).status_code == 200
    assert project.meta().fallback_consent["model"] == "mock:fixtures"

    await run(orch_fb, project, lambda: orch_fb.generate_code(project.id))
    meta = project.meta()
    assert project.exists("code") and meta.last_failure is None
    assert meta.fallback_consent is None                               # one operation only
    llm = [e for e in project.events(limit=5000) if e.get("type") == "llm" and e.get("status") == "ok"]
    assert llm and all(e.get("fallback_from") == "down:m" for e in llm[-3:])
    assert any("answered instead" in m["text"] for m in project.chat())


async def test_policy_api_validates_and_is_recorded(orch_fb, settings):
    from fastapi.testclient import TestClient
    from wingman.api import create_app
    project = orch_fb.store.create("P", "d")
    settings.force_mock = False
    client = TestClient(create_app(settings, orch_fb.router))
    assert client.put(f"/api/projects/{project.id}/fallback", json={"policy": "auto"}).status_code == 422  # none configured
    settings.fallback = FallbackConfig(model="g:flash")
    assert client.put(f"/api/projects/{project.id}/fallback", json={"policy": "sometimes"}).status_code == 422
    assert client.put(f"/api/projects/{project.id}/fallback", json={"policy": "auto"}).json()["policy"] == "auto"
    assert client.get(f"/api/projects/{project.id}/budget").json()["fallback"]["policy"] == "auto"
    cache = client.get(f"/api/projects/{project.id}/llm-cache").json()
    assert cache["entries"] == 0 and len(cache["consequences"]) == 3
