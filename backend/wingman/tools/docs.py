"""Human-readable renderings and structural diffs of artefacts."""

from __future__ import annotations

import re
from typing import Any

from ..models.design import DesignModel
from ..models.requirements import RequirementsDoc


def requirements_markdown(project_name: str, doc: RequirementsDoc) -> str:
    lines = [f"# Requirements: {project_name}", "", doc.summary, "", "## User roles", ""]
    lines += [f"- **{role.name}**: {role.description}" for role in doc.user_roles]
    for kind, heading in (("functional", "Functional requirements"), ("non-functional", "Non-functional requirements")):
        reqs = [r for r in doc.requirements if r.type == kind]
        if not reqs:
            continue
        lines += ["", f"## {heading}", ""]
        for r in reqs:
            lines += [f"### {r.id} {r.title} ({r.priority})", "", r.statement, "", "Acceptance criteria:", ""]
            lines += [f"- {c}" for c in r.acceptance_criteria]
            lines += ["", f"_Source: {', '.join(r.source) or 'n/a'}_"]
    for heading, items in (("Assumptions", doc.assumptions), ("Out of scope", doc.out_of_scope)):
        if items:
            lines += ["", f"## {heading}", ""] + [f"- {item}" for item in items]
    return "\n".join(lines) + "\n"


def requirements_diff(old: RequirementsDoc | None, new: RequirementsDoc) -> dict[str, list[str]]:
    before = {r.id: r for r in old.requirements} if old else {}
    after = {r.id: r for r in new.requirements}
    return {
        "added": [i for i in after if i not in before],
        "removed": [i for i in before if i not in after],
        "changed": [i for i in after if i in before and after[i] != before[i]],
    }


def describe_requirements_diff(diff: dict[str, list[str]], old: RequirementsDoc | None, new: RequirementsDoc) -> str:
    before = {r.id: r for r in old.requirements} if old else {}
    after = {r.id: r for r in new.requirements}
    lines = []
    for rid in diff["added"]:
        lines.append(f"- Added {rid}: {after[rid].statement}")
    for rid in diff["changed"]:
        lines.append(f"- Changed {rid}: was \"{before[rid].statement}\", now \"{after[rid].statement}\"")
    for rid in diff["removed"]:
        lines.append(f"- Removed {rid}: {before[rid].statement}")
    return "\n".join(lines) or "- (no requirement-level changes)"


def design_diff(old: DesignModel | None, new: DesignModel) -> dict[str, list[str]]:
    """Element-level diff; element refs use the same ids as the trace graph."""
    before, after = _elements(old) if old else {}, _elements(new)
    return {
        "added": [k for k in after if k not in before],
        "removed": [k for k in before if k not in after],
        "changed": [k for k in after if k in before and after[k] != before[k]],
    }


def _elements(design: DesignModel) -> dict[str, Any]:
    elements: dict[str, Any] = {}
    elements.update({f"actor:{a.name}": a for a in design.actors})
    elements.update({uc.id: uc for uc in design.use_cases})
    elements.update({f"class:{c.name}": c for c in design.classes})
    elements.update({s.id: s for s in design.sequences})
    elements.update({f"component:{c.name}": c for c in design.components})
    elements.update({f"node:{n.name}": n for n in design.deployment})
    elements.update({dd.id: dd for dd in design.decisions})
    return elements


def highest_number(ids: list[str], prefix: str) -> int:
    numbers = [int(m.group(1)) for i in ids if (m := re.fullmatch(rf"{prefix}-(\d+)", i))]
    return max(numbers, default=0)
