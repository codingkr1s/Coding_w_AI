"""DevOps (P6): decides how the application starts; deployment files are rendered from that by tools/deploy.py."""

from __future__ import annotations

from ..models.code import DeploymentSpec
from ..models.design import DesignModel
from .base import Agent, block, prompt


class DevOps(Agent):
    name = "devops"
    title = "DevOps"

    async def plan(self, design: DesignModel, sources: dict[str, str]) -> DeploymentSpec:
        self.activity("Working out how the application starts")
        parts = [
            block("Tech stack", design.tech_stack.model_dump_json(indent=1)),
            block("Deployment nodes", "\n".join(f"{n.name} ({n.kind}, {n.technology}): {', '.join(n.components)}"
                                                for n in design.deployment) or "(none)"),
            block("Source files", "\n\n".join(f"#### {p}\n{t[:5000]}" for p, t in sources.items())),
        ]
        return await self.ask("devops.plan", prompt("devops"), "\n".join(parts), DeploymentSpec, max_tokens=2000)

    async def explain_runtime(self, runtime: str, design: DesignModel | None, question: str) -> str:
        """Answer a question asked on Run & Preview, grounded in the recorded runtime state (free text)."""
        self.activity("Looking at the running application")
        parts = [
            block("Run & Preview state (recorded by Wingman)", runtime),
            *([block("Tech stack", design.tech_stack.model_dump_json(indent=1))] if design else []),
            block("Developer's question", f'"""\n{question}\n"""'),
        ]
        return await self.ask("devops.explain", prompt("devops_explain"), "\n".join(parts), max_tokens=3000)
