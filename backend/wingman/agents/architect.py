"""Software Architect (P2/P3): design model, revisions, explanations and alternatives."""

from __future__ import annotations

from ..models.design import DesignModel, DesignRevision
from ..models.requirements import RequirementsDoc
from .base import Agent, as_json, block, prompt


class Architect(Agent):
    name = "architect"
    title = "Software Architect"

    async def design(self, requirements: RequirementsDoc) -> DesignModel:
        self.activity("Designing use cases, classes, sequences, components and deployment")
        content = block("Approved requirements", as_json(requirements))
        return await self.ask("architect.design", prompt("architect_design"), content, DesignModel, max_tokens=32000)

    async def revise(self, design: DesignModel, requirements: RequirementsDoc, instruction: str) -> DesignRevision:
        self.activity("Updating the design model")
        content = "\n".join([
            block("Requirements", as_json(requirements)),
            block("Current design model", as_json(design)),
            block("Change request", f'"""\n{instruction}\n"""'),
        ])
        return await self.ask("architect.revise", prompt("architect_revise"), content, DesignRevision,
                              max_tokens=32000)

    async def explain(self, design: DesignModel, requirements: RequirementsDoc, question: str) -> str:
        self.activity("Thinking about your question")
        content = "\n".join([
            block("Requirements", as_json(requirements)),
            block("Design model", as_json(design)),
            block("Developer's question", f'"""\n{question}\n"""'),
        ])
        return await self.ask("architect.explain", prompt("architect_explain"), content, max_tokens=4000)
