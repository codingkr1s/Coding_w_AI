"""Runtime settings, read from environment variables (.env) and config/models.toml."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from .llm.budget import BudgetLimits
from .llm.fallback import FallbackConfig

REPO_ROOT = Path(__file__).resolve().parents[2]

MOCK_CHAIN = ["mock:fixtures"]


@dataclass(frozen=True)
class AgentModelConfig:
    """Fallback chain ("provider:model" entries) and reasoning effort for one agent."""

    chain: list[str]
    effort: str | None = None


@dataclass
class Settings:
    workspace: Path
    plantuml_url: str
    plantuml_public_fallback: bool
    anthropic_api_key: str | None
    openrouter_api_key: str | None
    ollama_url: str
    force_mock: bool
    default_agent: AgentModelConfig
    agents: dict[str, AgentModelConfig] = field(default_factory=dict)
    gemini_api_key: str | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    sandbox_image: str = "wingman-sandbox:1"
    allow_unsandboxed: bool = False  # run generated tests directly on the host (explicit opt-in only)
    budget: BudgetLimits = field(default_factory=BudgetLimits)
    llm_cache: bool = True           # reuse validated answers for identical requests (per project)
    # Optional fallback model ([fallback] in models.toml). Each project decides whether it may be used (llm/fallback.py).
    fallback: FallbackConfig | None = None

    def agent_config(self, agent: str) -> AgentModelConfig:
        if self.force_mock:
            return AgentModelConfig(chain=MOCK_CHAIN)
        return self.agents.get(agent, self.default_agent)


def load_settings(env_file: Path | None = None) -> Settings:
    load_dotenv(env_file or REPO_ROOT / ".env")

    models_path = Path(os.getenv("WINGMAN_MODELS", REPO_ROOT / "config" / "models.toml"))
    raw = tomllib.loads(models_path.read_text(encoding="utf-8")) if models_path.exists() else {}

    default = raw.get("default", {})
    default_cfg = AgentModelConfig(
        chain=list(default.get("chain", ["anthropic:claude-opus-5-5"])),
        effort=default.get("effort"),
    )
    agents = {
        name: AgentModelConfig(
            chain=list(cfg.get("chain", default_cfg.chain)),
            effort=cfg.get("effort", default_cfg.effort),
        )
        for name, cfg in raw.get("agents", {}).items()
    }

    return Settings(
        workspace=Path(os.getenv("WINGMAN_WORKSPACE") or REPO_ROOT / "workspace").resolve(),
        plantuml_url=os.getenv("PLANTUML_URL", "http://localhost:18080").rstrip("/"),
        plantuml_public_fallback=os.getenv("PLANTUML_PUBLIC_FALLBACK", "1") == "1",
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY") or None,
        openrouter_api_key=os.getenv("OPENROUTER_API_KEY") or None,
        openrouter_base_url=(os.getenv("OPENROUTER_BASE_URL") or "https://openrouter.ai/api/v1").rstrip("/"),
        gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
        sandbox_image=os.getenv("WINGMAN_SANDBOX_IMAGE", "wingman-sandbox:1"),
        allow_unsandboxed=os.getenv("WINGMAN_ALLOW_UNSANDBOXED", "").strip() == "1",
        ollama_url=os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/"),
        force_mock=os.getenv("WINGMAN_LLM", "").strip().lower() == "mock",
        default_agent=default_cfg,
        agents=agents,
        budget=BudgetLimits.from_dict(raw.get("budget", {})),
        llm_cache=os.getenv("WINGMAN_LLM_CACHE", "1").strip() != "0",
        fallback=_fallback_config(raw.get("fallback", {})),
    )


def _fallback_config(raw: dict) -> FallbackConfig | None:
    model = (os.getenv("WINGMAN_FALLBACK_MODEL") or raw.get("model") or "").strip()
    if not model or ":" not in model:
        return None
    return FallbackConfig(model=model, structured=bool(raw.get("structured", True)),
                          context_tokens=int(raw.get("context_tokens", 128_000)),
                          max_output_tokens=int(raw.get("max_output_tokens", 32_000)))
