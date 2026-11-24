"""LLM budget and result cache.

Every model call goes through `LLMRouter.complete`. When the caller passes a `CallScope`, the router
- checks the budget BEFORE each provider request (per operation and per project: calls, tokens, USD), and
- reuses a cached, validated result when exactly the same request was answered before.

Nothing here estimates prices: usage comes from the provider; unknown prices are reported as uncertain.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .router_errors import LLMUnavailableError

# Bump when prompts, schemas or the cache format change in a way that makes stored answers unusable.
CACHE_VERSION = 1


@dataclass(frozen=True)
class BudgetLimits:
    """None = unlimited. Defaults allow a full P1-P7 run of a large showcase plus a few changes."""

    max_calls_per_operation: int | None = 40
    max_calls_per_project: int | None = 400
    max_tokens_per_project: int | None = 4_000_000
    max_usd_per_project: float | None = 10.0

    @staticmethod
    def from_dict(raw: dict[str, Any], base: "BudgetLimits | None" = None) -> "BudgetLimits":
        base = base or BudgetLimits()
        values = {}
        for name in ("max_calls_per_operation", "max_calls_per_project", "max_tokens_per_project", "max_usd_per_project"):
            value = raw.get(name, getattr(base, name))
            values[name] = None if value in (None, "", 0) else (float(value) if name.endswith("usd_per_project") else int(value))
        return BudgetLimits(**values)

    def as_dict(self) -> dict[str, Any]:
        return {"max_calls_per_operation": self.max_calls_per_operation, "max_calls_per_project": self.max_calls_per_project,
                "max_tokens_per_project": self.max_tokens_per_project, "max_usd_per_project": self.max_usd_per_project}


class BudgetExceededError(LLMUnavailableError):
    """A limit would be exceeded by the next call. Raised before the call is made; nothing is spent."""

    def __init__(self, limit: str, used: float, allowed: float):
        self.limit, self.used, self.allowed = limit, used, allowed
        super().__init__(
            f"LLM budget reached ({LIMIT_TEXT.get(limit, limit)}: {used:g} of {allowed:g}). No further AI call was made and "
            "nothing was applied. Raise the limit under Activity › Budget, or continue with the parts that need no AI.")


LIMIT_TEXT = {
    "max_calls_per_operation": "AI calls in this operation",
    "max_calls_per_project": "AI calls in this project",
    "max_tokens_per_project": "tokens in this project",
    "max_usd_per_project": "USD spent in this project",
}


@dataclass
class OperationState:
    """One background job (e.g. "analyse change CH-2"): its id and how many provider requests it made."""

    op_id: str
    label: str
    calls: int = 0
    cached: int = 0
    fresh: bool = False          # an explicit "try again": do not reuse cached answers


@dataclass
class ProjectTotals:
    calls: int
    tokens: int
    usd: float


@dataclass
class CallScope:
    limits: BudgetLimits
    operation: OperationState
    totals: Callable[[], ProjectTotals]
    cache: "LLMCache | None" = None
    fresh: bool = False          # skip cache reads (an explicit "try again"); results are still stored
    fallback: Any = None         # llm.fallback.FallbackGrant: what this operation may do when the primary fails

    def check(self) -> None:
        t = self.totals()
        lim = self.limits
        for name, used, allowed in (
            ("max_calls_per_operation", self.operation.calls, lim.max_calls_per_operation),
            ("max_calls_per_project", t.calls, lim.max_calls_per_project),
            ("max_tokens_per_project", t.tokens, lim.max_tokens_per_project),
            ("max_usd_per_project", round(t.usd, 4), lim.max_usd_per_project),
        ):
            if allowed is not None and used >= allowed:
                raise BudgetExceededError(name, used, allowed)

    def counted(self) -> None:
        self.operation.calls += 1


class LLMCache:
    """Validated results per project, keyed by a fingerprint of everything that influences the answer."""

    def __init__(self, directory: Path):
        self.dir = directory

    @staticmethod
    def key(*, agent: str, task: str, chain: list[str], effort: str | None, system: str,
            messages: list[dict[str, Any]], schema: dict | None) -> str:
        payload = {
            "v": CACHE_VERSION, "agent": agent, "task": task, "chain": chain, "effort": effort, "system": system,
            "messages": [{"role": m.get("role"), "content": m.get("content")} for m in messages], "schema": schema,
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()

    def get(self, key: str) -> dict[str, Any] | None:
        path = self.dir / f"{key}.json"
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None  # a broken entry is a miss, never an error

    def put(self, key: str, entry: dict[str, Any]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / f"{key}.tmp"
        tmp.write_text(json.dumps({**entry, "stored_at": time.time()}), encoding="utf-8")
        tmp.replace(self.dir / f"{key}.json")

    def clear(self) -> int:
        if not self.dir.exists():
            return 0
        removed = 0
        for path in self.dir.glob("*.json"):
            path.unlink(missing_ok=True)
            removed += 1
        return removed

    def size(self) -> int:
        return len(list(self.dir.glob("*.json"))) if self.dir.exists() else 0


@dataclass
class CacheHit:
    value: Any
    model: str
    entry: dict[str, Any] = field(default_factory=dict)
