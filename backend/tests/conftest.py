from __future__ import annotations

import json
from pathlib import Path

import pytest

from wingman.config import AgentModelConfig, Settings
from wingman.llm import LLMRouter
from wingman.llm.mock_provider import FIXTURES, MockProvider
from wingman.models.design import DesignModel
from wingman.models.requirements import RequirementsDoc


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        workspace=tmp_path / "workspace",
        plantuml_url="http://localhost:18080",
        plantuml_public_fallback=False,
        anthropic_api_key=None,
        openrouter_api_key=None,
        ollama_url="http://localhost:1",
        force_mock=True,
        default_agent=AgentModelConfig(chain=["mock:fixtures"]),
    )


@pytest.fixture
def router(settings: Settings) -> LLMRouter:
    return LLMRouter(settings, providers={"mock": MockProvider(delay=0)})


@pytest.fixture
def requirements() -> RequirementsDoc:
    return RequirementsDoc.model_validate_json((FIXTURES / "analyst.draft.json").read_text())


@pytest.fixture
def design() -> DesignModel:
    return DesignModel.model_validate(json.loads((FIXTURES / "architect.design.json").read_text()))
