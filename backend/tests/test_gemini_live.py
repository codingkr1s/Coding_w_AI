"""Real Gemini API smoke test. Skipped unless you opt in; it uses a little quota.

    # put GEMINI_API_KEY=... in the repo's .env (git-ignored), then:
    cd backend
    WINGMAN_LIVE_TESTS=1 python -m pytest tests/test_gemini_live.py -m gemini_live -v -s
    # optional: GEMINI_SMOKE_MODEL=<model id>   (default gemini-3.5-flash-lite)
"""

import os

import pytest
from pydantic import BaseModel

from wingman.agents.base import as_json, block, prompt
from wingman.agents.coordinator import RouteDecision
from wingman.config import AgentModelConfig, load_settings
from wingman.llm import LLMRouter
from wingman.llm.gemini_provider import GeminiProvider
from wingman.llm.mock_provider import FIXTURES
from wingman.models.design import DesignModel
from wingman.models.requirements import RequirementsDoc

settings = load_settings()
MODEL = os.getenv("GEMINI_SMOKE_MODEL", "gemini-3.5-flash-lite")

pytestmark = [
    pytest.mark.gemini_live,
    pytest.mark.skipif(
        os.getenv("WINGMAN_LIVE_TESTS") != "1" or not settings.gemini_api_key,
        reason="set WINGMAN_LIVE_TESTS=1 and GEMINI_API_KEY (in .env) to call the real Gemini API",
    ),
]


class Point(BaseModel):
    x: int
    y: int


async def complete(system, content, schema=None, max_tokens=4000):
    settings.force_mock = False
    settings.default_agent = AgentModelConfig(chain=[f"gemini:{MODEL}"], effort="low")
    router = LLMRouter(settings, providers={"gemini": GeminiProvider(settings.gemini_api_key)})
    result = await router.complete(agent="analyst", task="live", system=system,
                                   messages=[{"role": "user", "content": content}],
                                   schema=schema, max_tokens=max_tokens)
    print(f"\n{result.model}: {result.usage.input_tokens} in / {result.usage.output_tokens} out, "
          f"${result.usage.cost_usd:.5f} (price known: {result.usage.cost_known}), attempts={result.attempts}")
    return result


async def test_text_generation():
    result = await complete("Answer in one short sentence.", "What is UML?")
    assert isinstance(result.value, str) and result.value.strip()


async def test_simple_structured_output():
    result = await complete("Return the requested point.", "Give me the point x=3, y=4.", Point)
    assert result.value == Point(x=3, y=4)


async def test_routing_schema():
    result = await complete(
        "Route the developer message. target: analyst or architect. intent: question, change, approve or other.",
        "Phase: design\nDeveloper message: Add a Payment class to the class diagram.", RouteDecision)
    assert result.value.target == "architect" and result.value.intent == "change"


async def test_requirements_schema():
    result = await complete(
        "You are a requirements analyst. Write a compact requirements document (max 4 requirements, ids REQ-1...).",
        "A small to-do app for one person: add, complete and delete tasks.", RequirementsDoc, max_tokens=8000)
    assert result.value.requirements


async def test_design_model_schema():
    """The largest Wingman schema, driven by the real Architect prompt and the fixture requirements."""
    requirements = RequirementsDoc.model_validate_json((FIXTURES / "analyst.draft.json").read_text())
    result = await complete(prompt("architect_design"), block("Approved requirements", as_json(requirements)),
                            DesignModel, max_tokens=32000)
    assert result.value.classes and result.value.use_cases


async def test_p1_clarification_round_with_the_real_analyst_prompt():
    from wingman.models.requirements import ClarificationRound
    content = block("Product description from the developer", '"""\nA small task manager for one person.\n"""') + \
        "This is clarification round 1. Number new questions from Q1."
    result = await complete(prompt("analyst_clarify"), content, ClarificationRound, max_tokens=4000)
    assert result.value.questions or result.value.ready_to_draft
    assert all(q.options and q.default for q in result.value.questions)


async def test_p3_design_revision_changes_what_was_asked_and_keeps_the_rest():
    """The riskiest P3 property: a revision returns the whole model, so unrelated parts may be lost."""
    from wingman.models.design import DesignRevision
    from wingman.tools.docs import design_diff, unrequested_removals
    requirements = RequirementsDoc.model_validate_json((FIXTURES / "analyst.draft.json").read_text())
    design = DesignModel.model_validate_json((FIXTURES / "architect.design.json").read_text())
    instruction = "Add a design decision that explains why SQLite is used instead of an in-memory list."
    content = "\n".join([block("Requirements", as_json(requirements)), block("Current design model", as_json(design)),
                         block("Change request", instruction)])
    result = await complete(prompt("architect_revise"), content, DesignRevision, max_tokens=32000)
    assert any(d.startswith("DD-") for d in design_diff(design, result.value.design)["added"])
    assert unrequested_removals(design, result.value.design, instruction) == []
