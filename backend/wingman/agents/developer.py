"""Developer (P4): implements the approved design as Python modules, layer by layer."""

from __future__ import annotations

from ..models.code import ModuleOutput
from ..models.design import DesignModel
from ..models.requirements import RequirementsDoc
from ..tools.codegen import (
    LayerPlan, element_requirements, import_path, module_map, package_name, relevant_sequences, skeleton,
)
from .base import Agent, as_json, block, prompt


class Developer(Agent):
    name = "engineer"  # the key "developer" is the human in chat messages
    title = "Developer"

    def _context(self, design: DesignModel, requirements: RequirementsDoc, plan: LayerPlan) -> list[str]:
        mapping = module_map(design)
        others = [n for n in mapping if n not in plan.classes]
        return [
            block("Tech stack", design.tech_stack.model_dump_json(indent=1)),
            block("Package", package_name(design)),
            block("Module map (class -> import path)", "\n".join(f"{n}: {import_path(p)}" for n, p in mapping.items())),
            block("Requirements", as_json(requirements)),
            block("Contracts of classes in lower layers (for imports only)", skeleton(design, others) or "(none)"),
        ]

    async def write_layer(self, design: DesignModel, requirements: RequirementsDoc, plan: LayerPlan) -> ModuleOutput:
        self.activity(f"Implementing {plan.path} ({', '.join(plan.classes)})")
        parts = self._context(design, requirements, plan) + [
            block("Module", f"{plan.path}\nLayer rule: {plan.rule}"),
            block("Classes to implement (the contract)", skeleton(design, plan.classes)),
            block("Requirement ids per class", "\n".join(f"{k}: {' '.join(v)}" for k, v in
                                                          element_requirements(design, plan.classes).items())),
            block("Sequence scenarios involving these classes", as_json_list(relevant_sequences(design, plan.classes))),
        ]
        return await self.ask(f"developer.{plan.layer}", prompt("developer_layer"), "\n".join(parts), ModuleOutput,
                              max_tokens=24000)

    async def write_entrypoint(self, design: DesignModel, requirements: RequirementsDoc,
                               plans: list[LayerPlan]) -> ModuleOutput:
        self.activity("Writing the entry point, requirements.txt and README")
        mapping = module_map(design)
        parts = [
            block("Tech stack", design.tech_stack.model_dump_json(indent=1)),
            block("Package", package_name(design)),
            block("Module map (class -> import path)", "\n".join(f"{n}: {import_path(p)}" for n, p in mapping.items())),
            block("Contracts of the implemented classes", skeleton(design, list(mapping))),
            block("Requirements summary", requirements.summary + "\n" + "\n".join(
                f"{r.id} {r.title}: {r.statement}" for r in requirements.requirements)),
            block("Components", "\n".join(f"{c.name} ({c.kind}, {c.technology}): {', '.join(c.classes)}"
                                          for c in design.components)),
        ]
        return await self.ask("developer.entrypoint", prompt("developer_entrypoint"), "\n".join(parts), ModuleOutput,
                              max_tokens=12000)

    async def revise(self, design: DesignModel, requirements: RequirementsDoc, files: dict[str, str],
                     instruction: str, class_names: list[str]) -> ModuleOutput:
        self.activity(f"Updating {', '.join(files)}")
        relevant = relevant_requirements(design, requirements, class_names)
        parts = [
            block("Package", package_name(design)),
            block("Design contract of the affected classes", skeleton(design, class_names) or "(none)"),
            block("Requirements of these classes", as_json(relevant)),
            block("Current files", "\n\n".join(f"#### {p}\n```python\n{t}\n```" for p, t in files.items())),
            block("What to do", instruction),
        ]
        return await self.ask("developer.revise", prompt("developer_revise"), "\n".join(parts), ModuleOutput,
                              max_tokens=24000)

    async def edit(self, files: dict[str, str], request: str) -> ModuleOutput:
        """A direct edit of the named files only (Change Studio "Edit code"): no design context, minimal tokens."""
        self.activity(f"Editing {', '.join(files)}")
        shown = "\n\n".join(f"#### {p}\n```\n{t}\n```" for p, t in files.items())
        parts = [block("Files the developer named (complete content)", shown), block("Requested edit", request)]
        return await self.ask("developer.edit", prompt("developer_edit"), "\n".join(parts), ModuleOutput, max_tokens=12000)


def relevant_requirements(design: DesignModel, requirements: RequirementsDoc, class_names: list[str]) -> RequirementsDoc:
    """Only the requirements the given classes realise (context minimisation). Falls back to all when none are linked."""
    wanted = {rid for ids in element_requirements(design, class_names).values() for rid in ids}
    subset = [r for r in requirements.requirements if r.id in wanted]
    return requirements.model_copy(update={"requirements": subset}) if subset else requirements


def as_json_list(items: list[dict]) -> str:
    import json
    return "```json\n" + json.dumps(items, indent=1) + "\n```" if items else "(none)"
