"""Project metadata: phase gates, artefact versions and the cost meter."""

from __future__ import annotations

from typing import Any

from typing import Literal

from pydantic import BaseModel

PHASES = ["requirements", "design", "refinement", "code", "tests", "deploy", "maintenance"]

# locked   - upstream not approved yet
# active   - an agent is producing the artefact, or the developer is answering questions
# review   - artefact ready; waiting for the developer to edit/discuss/approve
# approved - developer approved; downstream phases may build on it
# stale    - approved earlier, but an upstream artefact changed since
# failed   - the last agent job for this phase failed or was interrupted; the developer can retry
# blocked  - cannot proceed (for example no sandbox available to run tests)
PhaseStatus = Literal["locked", "active", "review", "approved", "stale", "failed", "blocked"]


class PhaseState(BaseModel):
    status: PhaseStatus = "locked"
    updated_at: float = 0.0
    note: str = ""


class CostMeter(BaseModel):
    usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0
    cached: int = 0              # answers reused from the cache (no provider request, no cost)
    uncertain: bool = False      # some call used a model without a known price: usd undercounts


class ProjectMeta(BaseModel):
    id: str
    name: str
    description: str
    created_at: float
    phases: dict[str, PhaseState]
    cost: CostMeter = CostMeter()
    versions: dict[str, int] = {}
    approved_versions: dict[str, int] = {}
    # Which upstream version an artefact was derived from, e.g. {"design": 3}
    # means the design was built from requirements version 3.
    basis: dict[str, int] = {}
    # Background job in flight (persisted so an interrupted job is detected after a restart).
    job: dict[str, str] | None = None
    # Why the last background job failed (wingman/failures.py), kept until the same step succeeds.
    last_failure: dict[str, Any] | None = None
    repair_attempts: int = 0
    # Per-project overrides of the LLM budget (see llm/budget.py); empty = the configured defaults.
    budget: dict[str, float | int | None] = {}
    # How the configured fallback model may be used (llm/fallback.py): disabled | ask | auto. Default: never.
    fallback_policy: str = "disabled"
    # "ask": a one-time permission for the next operation ({"model", "granted_at"}); cleared when that operation ends.
    fallback_consent: dict[str, Any] | None = None
