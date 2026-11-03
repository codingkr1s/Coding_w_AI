"""Deterministic DesignModel -> PlantUML views.

Diagrams are views of one model, so they cannot contradict each other. Every
element links back to the model ([[#wm:<kind>:<id>]]): clicking a class, use
case, actor or component in the rendered SVG opens its trace in the UI.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import quote

from ..models.design import DesignModel, SequenceDiagram

STYLE = """skinparam shadowing false
skinparam roundCorner 10
skinparam backgroundColor #FFFFFF
skinparam defaultFontColor #1E293B
skinparam ArrowColor #64748B
skinparam ArrowFontColor #475569
skinparam ActorBorderColor #4F46E5
skinparam ActorBackgroundColor #EEF2FF
skinparam UsecaseBorderColor #6366F1
skinparam UsecaseBackgroundColor #EEF2FF
skinparam RectangleBorderColor #94A3B8
skinparam ClassBorderColor #6366F1
skinparam ClassBackgroundColor #F8FAFC
skinparam ClassHeaderBackgroundColor #EEF2FF
skinparam StereotypeFontColor #6366F1
skinparam ParticipantBorderColor #6366F1
skinparam ParticipantBackgroundColor #EEF2FF
skinparam EntityBorderColor #6366F1
skinparam EntityBackgroundColor #EEF2FF
skinparam ControlBorderColor #6366F1
skinparam ControlBackgroundColor #EEF2FF
skinparam BoundaryBorderColor #6366F1
skinparam BoundaryBackgroundColor #EEF2FF
skinparam SequenceLifeLineBorderColor #94A3B8
skinparam SequenceGroupBorderColor #94A3B8
skinparam ComponentBorderColor #6366F1
skinparam ComponentBackgroundColor #EEF2FF
skinparam DatabaseBorderColor #6366F1
skinparam DatabaseBackgroundColor #EEF2FF
skinparam NodeBorderColor #94A3B8
skinparam NodeBackgroundColor #F8FAFC
skinparam CloudBorderColor #94A3B8
skinparam NoteBorderColor #EAB308
skinparam NoteBackgroundColor #FEFCE8"""

_VISIBILITY = {"public": "+", "private": "-", "protected": "#"}
_ARROWS = {"association": "-->", "aggregation": "o--", "composition": "*--", "dependency": "..>"}
_FRAGMENTS = {"alt", "opt", "loop", "else", "end"}


@dataclass
class DiagramView:
    name: str     # file stem, e.g. "classes", "seq-1"
    title: str
    kind: str     # use-case | class | sequence | component | deployment
    source: str


def render_views(design: DesignModel) -> list[DiagramView]:
    views = [
        DiagramView("use-cases", "Use cases", "use-case", use_case_diagram(design)),
        DiagramView("classes", "Classes", "class", class_diagram(design)),
    ]
    for seq in design.sequences:
        stem = "seq-" + re.sub(r"[^a-z0-9]+", "-", seq.id.lower()).strip("-").removeprefix("seq-")
        views.append(DiagramView(stem, f"{seq.id} {seq.title}", "sequence", sequence_diagram(design, seq)))
    views.append(DiagramView("components", "Components", "component", component_diagram(design)))
    views.append(DiagramView("deployment", "Deployment", "deployment", deployment_diagram(design)))
    return views


# --- use cases -------------------------------------------------------------

def use_case_diagram(d: DesignModel) -> str:
    systems = {a.name for a in d.actors if a.kind == "system"}
    lines = ["@startuml", "left to right direction", STYLE, "skinparam packageStyle rectangle"]
    for actor in d.actors:
        if actor.name not in systems:
            lines.append(f'actor "{_q(actor.name)}" as {_alias("A", actor.name)} {_link("actor", actor.name)}')
    lines.append(f'rectangle "{_q(d.system_name)}" {{')
    for uc in d.use_cases:
        lines.append(f'  usecase "{_q(uc.name)}\\n<size:10>{_q(uc.id)}</size>" as {_alias("UC", uc.id)} {_link("uc", uc.id)}')
    lines.append("}")
    for actor in d.actors:
        if actor.name in systems:
            lines.append(f'actor "{_q(actor.name)}" as {_alias("A", actor.name)} <<system>> {_link("actor", actor.name)}')

    actors = {a.name for a in d.actors}
    uc_ids = {uc.id for uc in d.use_cases}
    for uc in d.use_cases:
        uc_alias = _alias("UC", uc.id)
        for name in uc.actors:
            if name in systems:
                lines.append(f"{uc_alias} -- {_alias('A', name)}")
            elif name in actors:
                lines.append(f"{_alias('A', name)} -- {uc_alias}")
        for other in uc.includes:
            if other in uc_ids:
                lines.append(f"{uc_alias} ..> {_alias('UC', other)} : <<include>>")
        for other in uc.extends:
            if other in uc_ids:
                lines.append(f"{uc_alias} ..> {_alias('UC', other)} : <<extend>>")
    lines.append("@enduml")
    return "\n".join(lines)


# --- classes -------------------------------------------------------------

def class_diagram(d: DesignModel) -> str:
    lines = ["@startuml", STYLE, "skinparam classAttributeIconSize 0", "hide empty members"]
    if not d.classes:
        lines.append('note "No classes yet" as N0')
    for cls in d.classes:
        alias, link = _alias("C", cls.name), _link("class", cls.name)
        if cls.kind == "enum":
            lines.append(f'enum "{_q(cls.name)}" as {alias} {link} {{')
            lines.extend(f"  {_q(value)}" for value in cls.enum_values)
        elif cls.kind == "interface":
            lines.append(f'interface "{_q(cls.name)}" as {alias} {link} {{')
        else:
            lines.append(f'class "{_q(cls.name)}" as {alias} <<{cls.kind}>> {link} {{')
        for attr in cls.attributes:
            lines.append(f"  {_VISIBILITY[attr.visibility]} {_q(attr.name)}: {_q(attr.type)}")
        for method in cls.methods:
            params = ", ".join(f"{p.name}: {p.type}" for p in method.parameters)
            lines.append(f"  + {_q(method.name)}({_q(params)}): {_q(method.returns)}")
        lines.append("}")

    names = {cls.name for cls in d.classes}
    for rel in d.relationships:
        if rel.source not in names or rel.target not in names:
            continue
        source, target = _alias("C", rel.source), _alias("C", rel.target)
        label = f" : {_q(rel.label)}" if rel.label else ""
        if rel.kind == "inheritance":
            lines.append(f"{target} <|-- {source}{label}")
        elif rel.kind == "realization":
            lines.append(f"{target} <|.. {source}{label}")
        else:
            parts = [source]
            if rel.source_multiplicity:
                parts.append(f'"{_q(rel.source_multiplicity)}"')
            parts.append(_ARROWS[rel.kind])
            if rel.target_multiplicity:
                parts.append(f'"{_q(rel.target_multiplicity)}"')
            parts.append(target)
            lines.append(" ".join(parts) + label)
    lines.append("@enduml")
    return "\n".join(lines)


# --- sequences -------------------------------------------------------------

def sequence_diagram(d: DesignModel, seq: SequenceDiagram) -> str:
    actors = {a.name for a in d.actors}
    classes = {c.name: c.kind for c in d.classes}
    components = {c.name: c.kind for c in d.components}

    names = list(dict.fromkeys(seq.participants))
    for step in seq.steps:
        if step.kind in _FRAGMENTS:
            continue
        for name in (step.source, step.target):
            if name and name not in names:
                names.append(name)

    lines = ["@startuml", STYLE, "autonumber", "skinparam responseMessageBelowArrow true"]
    lines.extend(_participant(name, actors, classes, components) for name in names)

    active: dict[str, int] = defaultdict(int)
    fragments: list[str] = []
    # A return inside an alt branch that another branch follows must not end the
    # activation bar: the participant is still active in the next branch.
    keep_active = _steps_in_non_final_branches(seq)
    for index, step in enumerate(seq.steps):
        src = _alias("P", step.source) if step.source else ""
        tgt = _alias("P", step.target) if step.target else ""
        text = _q(step.text)
        if step.kind in ("call", "async", "create", "return") and not (src and tgt):
            continue
        if step.kind == "call":
            lines.append(f"{src} -> {tgt} : {text}")
            if step.target not in actors:
                lines.append(f"activate {tgt}")
                active[step.target] += 1
        elif step.kind == "async":
            lines.append(f"{src} ->> {tgt} : {text}")
        elif step.kind == "create":
            lines.append(f"{src} -> {tgt} : <<create>> {text}".rstrip())
        elif step.kind == "return":
            lines.append(f"{src} --> {tgt} : {text}")
            if active[step.source] > 0 and index not in keep_active:
                lines.append(f"deactivate {src}")
                active[step.source] -= 1
        elif step.kind == "note":
            anchor = src or tgt
            if anchor:
                lines.append(f"note over {anchor} : {text}")
        elif step.kind in ("alt", "opt", "loop"):
            lines.append(f"{step.kind} {text}".rstrip())
            fragments.append(step.kind)
        elif step.kind == "else":
            if fragments and fragments[-1] == "alt":
                lines.append(f"else {text}".rstrip())
        elif step.kind == "end":
            if fragments:
                fragments.pop()
                lines.append("end")
    lines.extend("end" for _ in fragments)
    lines.append("@enduml")
    return "\n".join(lines)


def _steps_in_non_final_branches(seq: SequenceDiagram) -> set[int]:
    """Indices of steps that sit in an alt branch followed by another branch (at any nesting depth)."""
    result: set[int] = set()
    stack: list[tuple[str, list[list[int]]]] = []

    def close() -> None:
        kind, branches = stack.pop()
        for branch in branches[:-1]:
            result.update(branch)
        if stack:
            stack[-1][1][-1].extend(i for branch in branches for i in branch)

    for index, step in enumerate(seq.steps):
        if step.kind in ("alt", "opt", "loop"):
            stack.append((step.kind, [[]]))
        elif step.kind == "else":
            if stack and stack[-1][0] == "alt":
                stack[-1][1].append([])
        elif step.kind == "end":
            if stack:
                close()
        elif stack:
            stack[-1][1][-1].append(index)
    while stack:
        close()
    return result


def _participant(name: str, actors: set[str], classes: dict[str, str], components: dict[str, str]) -> str:
    alias, label = _alias("P", name), _q(name)
    if name in actors:
        return f'actor "{label}" as {alias} {_link("actor", name)}'
    if name in classes:
        shape = {"controller": "control", "entity": "entity"}.get(classes[name], "participant")
        return f'{shape} "{label}" as {alias} {_link("class", name)}'
    if name in components:
        shape = {"database": "database", "frontend": "boundary"}.get(components[name], "participant")
        return f'{shape} "{label}" as {alias} {_link("component", name)}'
    return f'participant "{label}" as {alias}'


# --- components and deployment -------------------------------------------

def component_diagram(d: DesignModel) -> str:
    lines = ["@startuml", STYLE, "skinparam componentStyle uml2"]
    if not d.components:
        lines.append('note "No components yet" as N0')
    for comp in d.components:
        alias, link = _alias("K", comp.name), _link("component", comp.name)
        label = _q(comp.name) + (f"\\n<size:10>{_q(comp.technology)}</size>" if comp.technology else "")
        if comp.kind == "database":
            lines.append(f'database "{label}" as {alias} {link}')
        elif comp.kind == "external":
            lines.append(f'cloud "{label}" as {alias} {link}')
        else:
            lines.append(f'component "{label}" as {alias} <<{comp.kind}>> {link}')
    names = {comp.name for comp in d.components}
    for conn in d.connectors:
        if conn.source in names and conn.target in names:
            label = f" : {_q(conn.label)}" if conn.label else ""
            lines.append(f"{_alias('K', conn.source)} --> {_alias('K', conn.target)}{label}")
    lines.append("@enduml")
    return "\n".join(lines)


def deployment_diagram(d: DesignModel) -> str:
    kinds = {comp.name: comp.kind for comp in d.components}
    lines = ["@startuml", STYLE]
    if not d.deployment:
        lines.append('note "No deployment nodes yet" as N0')
    placed: dict[str, str] = {}
    for index, node in enumerate(d.deployment, start=1):
        keyword = "cloud" if node.kind == "cloud" else "node"
        stereotype = f" <<{node.kind}>>" if node.kind in ("container", "device", "browser") else ""
        label = _q(node.name) + (f"\\n<size:10>{_q(node.technology)}</size>" if node.technology else "")
        lines.append(f'{keyword} "{label}" as {_alias("N", f"{index}_{node.name}")}{stereotype} {{')
        for name in node.components:
            keyword_inner = "database" if kinds.get(name) == "database" else "component"
            alias = _alias("D", f"{index}_{name}")
            lines.append(f'  {keyword_inner} "{_q(name)}" as {alias} {_link("component", name)}')
            placed.setdefault(name, alias)
        lines.append("}")
    for conn in d.connectors:
        if conn.source in placed and conn.target in placed:
            label = f" : {_q(conn.label)}" if conn.label else ""
            lines.append(f"{placed[conn.source]} --> {placed[conn.target]}{label}")
    lines.append("@enduml")
    return "\n".join(lines)


# --- helpers -----------------------------------------------------------------

def _alias(prefix: str, name: str) -> str:
    return f"{prefix}_" + (re.sub(r"\W+", "_", name).strip("_") or "x")


def _q(text: str) -> str:
    return text.replace('"', "'").replace("\n", " ").strip()


def _link(kind: str, ident: str) -> str:
    return f"[[#wm:{kind}:{quote(ident, safe='')}]]"
