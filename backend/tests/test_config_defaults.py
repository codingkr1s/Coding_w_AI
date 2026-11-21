"""The shipped configuration: the university DeepSeek model on OpenRouter by default, no silent fallbacks, root .env found from any directory."""

import tomllib
from pathlib import Path

import pytest

from wingman.config import REPO_ROOT, load_settings

AGENTS = ["coordinator", "analyst", "architect", "reviewer", "engineer", "tester", "devops"]


@pytest.fixture
def clean_env(monkeypatch):
    for name in ("WINGMAN_LLM", "WINGMAN_MODELS", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)


UNIVERSITY_MODEL = "openrouter:deepseek/deepseek-v4.1-flash-1017"


def test_every_agent_uses_exactly_the_university_model_without_fallback(clean_env, tmp_path):
    tomllib.loads((REPO_ROOT / "config" / "models.toml").read_text(encoding="utf-8"))
    settings = load_settings(tmp_path / "missing.env")
    assert settings.force_mock is False
    for agent in AGENTS:
        assert settings.agent_config(agent).chain == [UNIVERSITY_MODEL], agent   # no other model, no paid fallback
    assert settings.agent_config("unknown-agent").chain == [UNIVERSITY_MODEL]


def test_shipped_budget_limits_for_the_first_real_showcase(clean_env, tmp_path):
    budget = load_settings(tmp_path / "missing.env").budget
    assert budget.max_calls_per_project == 150 and budget.max_usd_per_project == 3.0
    assert budget.max_calls_per_operation is not None


def test_without_a_key_gemini_is_reported_unavailable_not_replaced_by_mock(clean_env, tmp_path):
    assert load_settings(tmp_path / "missing.env").gemini_api_key is None


def test_key_in_the_root_env_file_is_found_from_any_working_directory(clean_env, tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=placeholder-not-a-real-key\nPLANTUML_PUBLIC_FALLBACK=0\n")
    monkeypatch.chdir(tmp_path)
    settings = load_settings(env_file)
    assert settings.gemini_api_key is not None and settings.plantuml_public_fallback is False
    assert Path(REPO_ROOT / ".env.example").exists()


def test_empty_key_counts_as_missing(clean_env, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=\nWINGMAN_LLM=\n")
    settings = load_settings(env_file)
    assert settings.gemini_api_key is None and settings.force_mock is False
