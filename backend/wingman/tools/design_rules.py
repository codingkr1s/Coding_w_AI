"""Rule-based design checks: coverage, dangling references, cross-diagram consistency, naming.

These run without an LLM, so they are fast, free and always give the same
answer. The Design Reviewer adds a semantic LLM review on top.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from ..models.design import DesignModel
from ..models.requirements import RequirementsDoc
from ..models.review import Finding, Severity


def check_design(design: DesignModel, requirements: RequirementsDoc) -> tuple[list[Finding], dict[str, list[str]]]:
    findings: list[Finding] = []

    def add(severity: Severity, category: str, message: str, elements: list[str], suggestion: str = "", *,
            rule: str, subject: str = "") -> None:
        findings.append(Finding(id=f"R-{len(findings) + 1}", severity=severity, category=category,
                                message=message, elements=elements, suggestion=suggestion, source="rule",
                                rule=rule, subject=subject))

    reqs = {r.id: r for r in requirements.requirements}
    actors = {a.name for a in design.actors}
    use_cases = {u.id: u for u in design.use_cases}
    classes = {c.name: c for c in design.classes}
    components = {c.name for c in design.components}

    # Duplicates break the trace graph and the generated code.
    for label, names in (
        ("class", [c.name for c in design.classes]),
        ("use case", [u.id for u in design.use_cases]),
        ("sequence", [s.id for s in design.sequences]),
        ("component", [c.name for c in design.components]),
    ):
        for name, count in Counter(names).items():
            if count > 1:
                add("error", "consistency", f"The {label} '{name}' is defined {count} times.", [name],
                    rule=f"duplicate-{label.replace(' ', '-')}", subject=name)

    # Requirement coverage.
    coverage = {rid: [u.id for u in design.use_cases if rid in u.requirement_ids] for rid in reqs}
    by_code: set[str] = set()
    for cls in design.classes:
        by_code |= set(cls.requirement_ids)
        for method in cls.methods:
            by_code |= set(method.requirement_ids)
    referenced = set(by_code)
    for item in [*design.use_cases, *design.components, *design.decisions]:
        referenced |= set(item.requirement_ids)

    for rid, req in reqs.items():
        if req.type == "functional":
            if not coverage[rid]:
                add("error", "coverage", f"{rid} ({req.title}) is not realized by any use case.", [rid],
                    "Add it to the use case that delivers it, or create a new use case.", rule="uncovered-requirement")
            elif rid not in by_code:
                add("warning", "coverage", f"{rid} ({req.title}) has a use case but no class or method implements it.",
                    [rid, *coverage[rid]], "Reference it from the method that implements the behaviour.", rule="unimplemented-requirement")
        elif rid not in referenced:
            add("warning", "coverage", f"{rid} ({req.title}) is not addressed by any design element or decision.",
                [rid], "Reference it from the component or design decision that satisfies it.",
                rule="unaddressed-requirement")

    for rid in sorted(referenced - set(reqs)):
        add("error", "consistency", f"The design references {rid}, which is not in the requirements.", [rid],
            "Remove the reference, or add the requirement first.", rule="unknown-requirement", subject=rid)

    # Use cases.
    for uc in design.use_cases:
        if not uc.actors:
            add("warning", "completeness", f"{uc.id} ({uc.name}) has no actor.", [uc.id], rule="use-case-without-actor")
        for name in uc.actors:
            if name not in actors:
                add("error", "consistency", f"{uc.id} names the actor '{name}', which is not defined.", [uc.id],
                    rule="undefined-actor", subject=name)
        for other in uc.includes + uc.extends:
            if other not in use_cases:
                add("error", "consistency", f"{uc.id} includes or extends the unknown use case {other}.", [uc.id],
                    rule="unknown-use-case", subject=other)

    # Relationships.
    for rel in design.relationships:
        for end in (rel.source, rel.target):
            if end not in classes:
                add("error", "consistency", f"The relationship '{rel.label}' refers to the unknown class '{end}'.",
                    [f"class:{end}"], rule="unknown-class", subject=end)
        if rel.kind in ("association", "aggregation", "composition") and not (
            rel.source_multiplicity and rel.target_multiplicity
        ):
            add("warning", "completeness", f"The relationship {rel.source} -> {rel.target} lacks multiplicities.",
                [f"class:{rel.source}", f"class:{rel.target}"], "Give both ends a multiplicity such as 1 or 0..*.",
                rule="missing-multiplicity")

    # Sequences: the class diagram and the sequence diagrams must agree.
    allowed = actors | set(classes) | components
    for seq in design.sequences:
        for uc_id in seq.use_case_ids:
            if uc_id not in use_cases:
                add("error", "consistency", f"{seq.id} refers to the unknown use case {uc_id}.", [seq.id],
                    rule="unknown-use-case", subject=uc_id)
        for name in seq.participants:
            if name not in allowed:
                add("warning", "consistency", f"{seq.id} has the participant '{name}', which is not an actor, "
                    "class or component.", [seq.id], rule="unknown-participant", subject=name)
        for step in seq.steps:
            if step.kind not in ("call", "async") or step.target not in classes:
                continue
            method = method_name(step.text)
            methods = {m.name for m in classes[step.target].methods}
            if method is None:
                add("warning", "consistency", f"{seq.id}: the message '{step.text}' to {step.target} does not "
                    "name a method.", [seq.id, f"class:{step.target}"], "Write it as method_name(args).", rule="message-without-method")
            elif method not in methods:
                add("error", "consistency", f"{seq.id} calls {step.target}.{method}(), which is not a method "
                    f"of {step.target}.", [seq.id, f"class:{step.target}"],
                    f"Add {method}() to {step.target} or call an existing method.",
                    rule="unknown-method", subject=f"{step.target}.{method}")

    musts = {rid for rid, r in reqs.items() if r.priority == "must"}
    with_sequence = {uc_id for seq in design.sequences for uc_id in seq.use_case_ids}
    for uc in design.use_cases:
        if set(uc.requirement_ids) & musts and uc.id not in with_sequence:
            add("info", "completeness", f"{uc.id} ({uc.name}) realizes a must requirement but has no sequence "
                "diagram.", [uc.id], rule="missing-sequence")

    # Components, connectors and deployment.
    owners: dict[str, list[str]] = defaultdict(list)
    for comp in design.components:
        for name in comp.classes:
            if name in classes:
                owners[name].append(comp.name)
            else:
                add("error", "consistency", f"The component '{comp.name}' lists the unknown class '{name}'.",
                    [f"component:{comp.name}"], rule="unknown-class", subject=name)
    for name in classes:
        if not owners[name]:
            add("warning", "completeness", f"The class {name} does not belong to any component.", [f"class:{name}"],
                rule="class-without-component")
        elif len(owners[name]) > 1:
            add("warning", "consistency", f"The class {name} belongs to several components: "
                f"{', '.join(owners[name])}.", [f"class:{name}"], rule="class-in-several-components", subject=name)
    for conn in design.connectors:
        for end in (conn.source, conn.target):
            if end not in components:
                add("error", "consistency", f"A connector refers to the unknown component '{end}'.", [end],
                    rule="unknown-component", subject=end)
    deployed = {name for node in design.deployment for name in node.components}
    for node in design.deployment:
        for name in node.components:
            if name not in components:
                add("error", "consistency", f"The node '{node.name}' deploys the unknown component '{name}'.",
                    [f"node:{node.name}"], rule="unknown-component", subject=name)
    if design.deployment:
        for comp in design.components:
            if comp.kind != "external" and comp.name not in deployed:
                add("warning", "completeness", f"The component '{comp.name}' is not deployed on any node.",
                    [f"component:{comp.name}"], rule="undeployed-component")

    # Naming conventions (the names become code identifiers).
    for cls in design.classes:
        if not re.fullmatch(r"[A-Z][A-Za-z0-9]*", cls.name):
            add("warning", "naming", f"The class name '{cls.name}' is not PascalCase.", [f"class:{cls.name}"], rule="naming")
        elif looks_plural(cls.name):
            add("warning", "naming", f"The class name '{cls.name}' looks plural; use a singular noun.",
                [f"class:{cls.name}"], rule="naming")
        for method in cls.methods:
            if not re.fullmatch(r"[a-z_][a-z0-9_]*", method.name):
                add("warning", "naming", f"The method name {cls.name}.{method.name} is not snake_case.",
                    [f"class:{cls.name}"], rule="naming")
    for uc in design.use_cases:
        if len(uc.name.split()) < 2:
            add("info", "naming", f"The use case name '{uc.name}' should read as verb + object.", [uc.id], rule="naming")

    return findings, coverage


def method_name(text: str) -> str | None:
    match = re.match(r"\s*(?:\w+\.)*([A-Za-z_]\w*)\s*\(", text)
    return match.group(1) if match else None


def looks_plural(name: str) -> bool:
    words = re.findall(r"[A-Z][a-z0-9]*", name)
    last = (words[-1] if words else name).lower()
    return last.endswith("ies") or (last.endswith("s") and not last.endswith(("ss", "us", "is", "os")))
