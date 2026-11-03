"""Project metadata: phase gates, artefact versions and the cost meter."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

PHASES = ["requirements", "design", "refinement", "code", "tests", "deploy", "maintenance"]

# locked   - upstream not approved yet
# active   - an agent is producing the artefact, or the developer is answering questions
# review   - artefact ready; waiting for the developer to edit/discuss/approve
# approved - developer approved; downstream phases may build on it
# stale    - approved earlier, but an upstream artefact changed since
PhaseStatus = Literal["locked", "active", "review", "approved", "stale"]


class PhaseState(BaseModel):
    status: PhaseStatus = "locked"
    updated_at: float = 0.0
    note: str = ""


class CostMeter(BaseModel):
    usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0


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
