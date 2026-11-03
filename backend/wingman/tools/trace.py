"""Traceability graph: requirement <-> use case <-> class/method <-> sequence <-> component.

Built deterministically from the artefacts' id references. Code and tests join
the graph in later milestones through trace tags in docstrings.
"""

from __future__ import annotations

from typing import Any

from ..models.design import DesignModel
from ..models.requirements import RequirementsDoc


def build_trace(requirements: RequirementsDoc | None, design: DesignModel | None) -> dict[str, Any]:
    nodes: dict[str, dict[str, str]] = {}
    edges: list[dict[str, str]] = []

    def node(ident: str, kind: str, label: str, detail: str = "") -> None:
        nodes[ident] = {"id": ident, "type": kind, "label": label, "detail": detail}

    def edge(source: str, target: str, kind: str, detail: str = "") -> None:
        edges.append({"source": source, "target": target, "kind": kind, "detail": detail})

    reqs = requirements.requirements if requirements else []
    for req in reqs:
        node(req.id, "requirement", req.title, req.statement)

    if design:
        for actor in design.actors:
            node(f"actor:{actor.name}", "actor", actor.name, actor.description)
        for uc in design.use_cases:
            node(uc.id, "use-case", uc.name, uc.description)
            for rid in uc.requirement_ids:
                edge(uc.id, rid, "realizes")
            for name in uc.actors:
                edge(f"actor:{name}", uc.id, "participates in")
            for other in uc.includes:
                edge(uc.id, other, "includes")
            for other in uc.extends:
                edge(uc.id, other, "extends")
        for cls in design.classes:
            ident = f"class:{cls.name}"
            node(ident, "class", cls.name, cls.description)
            for rid in cls.requirement_ids:
                edge(ident, rid, "supports")
            for method in cls.methods:
                for rid in method.requirement_ids:
                    edge(ident, rid, "implements", f"{method.name}()")
        class_names = {cls.name for cls in design.classes}
        for seq in design.sequences:
            node(seq.id, "sequence", seq.title)
            for uc_id in seq.use_case_ids:
                edge(seq.id, uc_id, "illustrates")
            for name in seq.participants:
                if name in class_names:
                    edge(seq.id, f"class:{name}", "involves")
        for comp in design.components:
            ident = f"component:{comp.name}"
            node(ident, "component", comp.name, comp.technology)
            for name in comp.classes:
                edge(ident, f"class:{name}", "contains")
            for rid in comp.requirement_ids:
                edge(ident, rid, "supports")
        for dd in design.decisions:
            node(dd.id, "decision", dd.title, dd.decision)
            for rid in dd.requirement_ids:
                edge(dd.id, rid, "justifies")

    return {"nodes": list(nodes.values()), "edges": edges, "matrix": _matrix(reqs, design)}


def _matrix(reqs: list, design: DesignModel | None) -> list[dict[str, Any]]:
    rows = []
    for req in reqs:
        row: dict[str, Any] = {
            "id": req.id, "title": req.title, "type": req.type, "priority": req.priority,
            "use_cases": [], "classes": [], "methods": [], "sequences": [], "components": [],
            "decisions": [], "code": [], "tests": [],
        }
        if design:
            row["use_cases"] = [uc.id for uc in design.use_cases if req.id in uc.requirement_ids]
            for cls in design.classes:
                hits = [m.name for m in cls.methods if req.id in m.requirement_ids]
                if hits or req.id in cls.requirement_ids:
                    row["classes"].append(cls.name)
                row["methods"].extend(f"{cls.name}.{name}" for name in hits)
            ucs = set(row["use_cases"])
            row["sequences"] = [s.id for s in design.sequences if ucs & set(s.use_case_ids)]
            classes = set(row["classes"])
            row["components"] = [
                c.name for c in design.components if req.id in c.requirement_ids or classes & set(c.classes)
            ]
            row["decisions"] = [dd.id for dd in design.decisions if req.id in dd.requirement_ids]
        if row["use_cases"] and row["classes"] or (req.type == "non-functional" and (row["components"] or row["decisions"])):
            row["status"] = "covered"
        elif row["use_cases"] or row["classes"] or row["decisions"]:
            row["status"] = "partial"
        else:
            row["status"] = "missing"
        rows.append(row)
    return rows
