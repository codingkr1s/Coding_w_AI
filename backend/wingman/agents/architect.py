"""Software Architect (P2/P3): design model, revisions, explanations and alternatives."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..models.design import DesignModel, DesignRevision
from ..models.requirements import RequirementsDoc
from .base import Agent, as_json, block, prompt

if TYPE_CHECKING:
    from ..tools.registry import Toolbox


class Architect(Agent):
    name = "architect"
    title = "Software Architect"

    async def design(self, requirements: RequirementsDoc) -> DesignModel:
        self.activity("Designing use cases, classes, sequences, components and deployment")
        content = block("Approved requirements", as_json(requirements))
        return await self.ask("architect.design", prompt("architect_design"), content, DesignModel, max_tokens=32000)

    async def revise(self, design: DesignModel, requirements: RequirementsDoc, instruction: str,
                     toolbox: "Toolbox | None" = None) -> DesignRevision:
        self.activity("Updating the design model")
        observations = await self.investigate(
            "Before revising the design for this request, check the evidence you need (rule findings, the elements and "
            "requirements involved, what they are linked to):\n" + instruction, toolbox, max_steps=2) if toolbox else ""
        content = "\n".join([
            block("Requirements", as_json(requirements)),
            block("Current design model", as_json(design)),
            block("Change request", f'"""\n{instruction}\n"""'),
            *([block("What you looked at first", observations)] if observations else []),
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
