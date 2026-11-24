"""Endpoints for the model fallback policy and the LLM cache (registered by api.create_app)."""

from __future__ import annotations

import json
import time
from collections import Counter
from typing import Any, Callable

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .config import Settings
from .store import Project


class FallbackPolicyIn(BaseModel):
    policy: str = Field(pattern="^(disabled|ask|auto)$")


class FallbackConsentIn(BaseModel):
    model: str = Field(min_length=3, max_length=200)


def fallback_view(settings: Settings, project: Project) -> dict[str, Any]:
    meta = project.meta()
    cfg = None if settings.force_mock else settings.fallback
    primary = settings.agent_config("engineer").chain
    return {"configured": cfg.as_dict() if cfg else None, "policy": meta.fallback_policy if cfg else "disabled",
            "consent": meta.fallback_consent, "primary": primary,
            "note": ("Used only when the primary model fails in a way another model can help with (outage, rate limit on "
                     "another provider, unsupported response mode, invalid structure after repair). Never for budget or "
                     "spending limits, key or configuration errors, or refusals.")}


def cache_summary(project: Project, enabled: bool) -> dict[str, Any]:
    """What clearing the cache would remove: counts per agent/task and model, no content (no prompts, no secrets)."""
    directory = project.internal / "llm-cache"
    by_agent: Counter[str] = Counter()
    by_model: Counter[str] = Counter()
    oldest = newest = None
    entries = 0
    for path in directory.glob("*.json") if directory.exists() else []:
        entries += 1
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            by_agent["(unreadable)"] += 1
            continue
        by_agent[f"{entry.get('agent', '?')} · {str(entry.get('task', '?')).split('.')[0]}"] += 1
        by_model[str(entry.get("model", "?"))] += 1
        stored = entry.get("stored_at")
        if isinstance(stored, (int, float)):
            oldest = stored if oldest is None else min(oldest, stored)
            newest = stored if newest is None else max(newest, stored)
    return {"enabled": enabled, "entries": entries, "by_agent": dict(by_agent.most_common(12)),
            "by_model": dict(by_model), "oldest": oldest, "newest": newest,
            "consequences": [
                "Only stored AI answers of this project are removed; requirements, design, code, tests and history stay "
                "exactly as they are.",
                "Steps that would have re-used a stored answer (for example re-running after a failure) make new AI calls, "
                "which cost money and count against the budget.",
                "A new call can answer differently from the stored one.",
            ]}


def register(app: FastAPI, settings: Settings, orchestrator: Any, project_or_404: Callable[[str], Project]) -> None:
    @app.get("/api/projects/{project_id}/fallback")
    async def get_fallback(project_id: str) -> dict:
        return fallback_view(settings, project_or_404(project_id))

    @app.put("/api/projects/{project_id}/fallback")
    async def put_fallback(project_id: str, body: FallbackPolicyIn) -> dict:
        project = project_or_404(project_id)
        if orchestrator.is_busy(project_id):
            raise HTTPException(status_code=409, detail="The agents are still working; change the policy afterwards.")
        if settings.fallback is None and body.policy != "disabled":
            raise HTTPException(status_code=422, detail="No fallback model is configured ([fallback] in config/models.toml).")
        meta = project.meta()
        meta.fallback_policy = body.policy
        if body.policy == "disabled":
            meta.fallback_consent = None
        project.save_meta(meta)
        orchestrator._record_change(project, "fallback_policy", f"Fallback policy set to {body.policy}"
                                    + (f" ({settings.fallback.model})" if settings.fallback else ""))
        return fallback_view(settings, project)

    @app.post("/api/projects/{project_id}/fallback/consent")
    async def consent_fallback(project_id: str, body: FallbackConsentIn) -> dict:
        """One-time permission ("ask" policy): the next operation may use the fallback if the primary fails again."""
        project = project_or_404(project_id)
        cfg = settings.fallback
        if cfg is None or body.model != cfg.model:
            raise HTTPException(status_code=422, detail="That model is not the configured fallback.")
        meta = project.meta()
        if meta.fallback_policy != "ask":
            raise HTTPException(status_code=409, detail="One-time permission applies to the 'ask before switching' policy.")
        if orchestrator.is_busy(project_id):
            raise HTTPException(status_code=409, detail="The agents are still working; try again in a moment.")
        meta.fallback_consent = {"model": cfg.model, "granted_at": time.time()}
        project.save_meta(meta)
        orchestrator._record_change(project, "fallback_consent", f"Allowed {cfg.model} once for the next step")
        return fallback_view(settings, project)

    @app.get("/api/projects/{project_id}/llm-cache")
    async def get_cache(project_id: str) -> dict:
        project = project_or_404(project_id)
        return cache_summary(project, orchestrator.llm_cache(project) is not None)
