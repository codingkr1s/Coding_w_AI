"""Design quality assurance on top of the rule checks: group findings by root cause, propose deterministic repairs.

Nothing here calls an LLM. Three things happen:

1. `group_findings` turns many findings into a few root causes. Eleven use cases naming the same undefined actor are
   one problem ("Undefined actor: Librarian"), not eleven; the sequence participants that name the same actor belong
   to the same group.
2. `propose_repairs` looks for repairs that the model itself (or its previous version, or the requirements) proves.
   A repair is `safe` only when it is unambiguous and changes nothing but the broken references: Wingman may then apply
   it to a freshly generated, unapproved design and record it. Everything else is a proposal for the developer.
3. `apply_repairs` applies repairs and `verify_repairs` checks that they resolved their groups, introduced no new
   blocking problem and touched nothing outside the elements they announced.

What is deliberately not repaired: a missing actor without evidence (Wingman would invent architecture), a class that
a revision removed (the removal may have been intended; restoring it is proposed, not applied), duplicates that differ
in content, and every semantic finding of the AI review.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel

from ..models.design import Actor, DesignModel
from ..models.requirements import RequirementsDoc
from ..models.review import Finding, Severity
from .design_rules import check_design, method_name
from .docs import design_diff

_RANK = {"error": 0, "warning": 1, "info": 2}


class FindingGroup(BaseModel):
    key: str
    rule: str
    subject: str = ""
    severity: Severity
    source: Literal["rule", "llm"] = "rule"
    title: str
    explanation: str
    finding_ids: list[str]
    elements: list[str]
    messages: list[str]
    suggestion: str = ""
    repair_ids: list[str] = []
    # The Architect already returned the design unchanged for this cause at the current version (no repeat call).
    fix_unchanged: bool = False
    status: Literal["open", "revised", "accepted", "uncertain"] = "open"   # AI findings only; rule findings disappear when fixed
    status_note: str = ""


class RepairChange(BaseModel):
    element: str
    before: str
    after: str


class Repair(BaseModel):
    id: str
    kind: Literal["restore", "normalize", "add-actor", "dedupe"]
    title: str
    explanation: str
    evidence: str
    safe: bool
    group_keys: list[str]
    changes: list[RepairChange]
    touches: list[str]
    collection: str = ""
    name_from: str = ""
    name_to: str = ""
    payload: dict[str, Any] | None = None


class DesignQuality(BaseModel):
    groups: list[FindingGroup]
    repairs: list[Repair]
    blocking: int
    blocking_groups: int
    needs_judgement: list[str]


# --- 1. Root causes -------------------------------------------------------------------------------------------------

# Rules whose findings share a cause when they share a subject (one broken name), and rules whose findings are the
# same kind of gap across many elements (one group per rule).
_BY_SUBJECT = {"undefined-actor", "unknown-participant", "unknown-class", "unknown-component", "unknown-use-case",
               "unknown-requirement", "unknown-method", "duplicate-class", "duplicate-use-case", "duplicate-sequence",
               "duplicate-component", "class-in-several-components"}

# Reports written before findings carried rule/subject: derive them from the message.
_LEGACY = [
    (re.compile(r"names the actor '(.+)', which is not defined"), "undefined-actor"),
    (re.compile(r"has the participant '(.+)', which is not an actor"), "unknown-participant"),
    (re.compile(r"refers to the unknown class '(.+)'"), "unknown-class"),
    (re.compile(r"lists the unknown class '(.+)'"), "unknown-class"),
    (re.compile(r"unknown component '(.+)'"), "unknown-component"),
    (re.compile(r"unknown use case (\S+?)\.?$"), "unknown-use-case"),
    (re.compile(r"references (\S+), which is not in the requirements"), "unknown-requirement"),
    (re.compile(r"calls (\w+)\.(\w+)\(\), which is not a method"), "unknown-method"),
    (re.compile(r"The (class|use case|sequence|component) '(.+)' is defined \d+ times"), "duplicate"),
    (re.compile(r"realizes a must requirement but has no sequence diagram"), "missing-sequence"),
    (re.compile(r"is not realized by any use case"), "uncovered-requirement"),
    (re.compile(r"has a use case but no class or method implements it"), "unimplemented-requirement"),
    (re.compile(r"is not addressed by any design element"), "unaddressed-requirement"),
    (re.compile(r"lacks multiplicities"), "missing-multiplicity"),
    (re.compile(r"does not belong to any component"), "class-without-component"),
    (re.compile(r"is not deployed on any node"), "undeployed-component"),
    (re.compile(r"has no actor\."), "use-case-without-actor"),
    (re.compile(r"PascalCase|snake_case|looks plural|verb \+ object"), "naming"),
]


def classify(finding: Finding) -> tuple[str, str]:
    """(rule, subject) of a finding; LLM findings have no shared rule and stay one group each."""
    if finding.source == "llm":
        return f"ai-review:{finding.id}", ""
    if finding.rule:
        return finding.rule, finding.subject
    for pattern, rule in _LEGACY:
        match = pattern.search(finding.message)
        if not match:
            continue
        if rule == "unknown-method":
            return rule, f"{match.group(1)}.{match.group(2)}"
        if rule == "duplicate":
            return f"duplicate-{match.group(1).replace(' ', '-')}", match.group(2)
        return rule, match.group(1) if match.groups() else ""
    return "other", finding.message


def group_findings(findings: list[Finding], design: DesignModel | None = None) -> list[FindingGroup]:
    keyed: dict[str, list[Finding]] = {}
    rules: dict[str, tuple[str, str]] = {}
    for f in findings:
        rule, subject = classify(f)
        key = f"{rule}:{subject}" if rule in _BY_SUBJECT or rule == "other" else rule
        keyed.setdefault(key, []).append(f)
        rules[key] = (rule, subject)

    # A sequence participant that names an undefined actor has the same cause as the use cases naming it.
    for key in [k for k in keyed if rules[k][0] == "unknown-participant"]:
        target = f"undefined-actor:{rules[key][1]}"
        if target in keyed:
            keyed[target] += keyed.pop(key)

    groups = []
    for key, items in keyed.items():
        rule, subject = rules[key]
        severity = min((f.severity for f in items), key=_RANK.__getitem__)
        elements = list(dict.fromkeys(e for f in items for e in f.elements))
        title, explanation = _describe(rule, subject, items, elements, design)
        groups.append(FindingGroup(
            key=key, rule=rule, subject=subject, severity=severity, source=items[0].source, title=title,
            explanation=explanation, finding_ids=[f.id for f in items], elements=elements,
            messages=[f.message for f in items], suggestion=next((f.suggestion for f in items if f.suggestion), ""),
            status=items[0].status if all(f.status == items[0].status for f in items) else "open",
            status_note=items[0].status_note))
    groups.sort(key=lambda g: (_RANK[g.severity], g.source == "llm", -len(g.finding_ids)))
    return groups


def _plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word if n == 1 else (many or word + 's')}"


def _describe(rule: str, subject: str, items: list[Finding], elements: list[str],
              design: DesignModel | None) -> tuple[str, str]:
    n = len(items)
    ucs = [e for e in elements if e.startswith("UC-")]
    seqs = [e for e in elements if e.startswith("SEQ-")]
    if rule == "undefined-actor":
        parts = [_plural(len(ucs), "use case")] + ([_plural(len(seqs), "sequence diagram")] if seqs else [])
        defined = f" The design defines {_plural(len(design.actors), 'actor')}." if design is not None else ""
        return (f"Undefined actor: {subject}",
                f"{' and '.join(parts)} refer to the role '{subject}', but the role is missing from the "
                f"design's actor list.{defined} Diagrams and traceability cannot connect these use cases to a user.")
    if rule == "unknown-participant":
        return (f"Unknown participant: {subject}",
                f"{_plural(len(seqs), 'sequence diagram')} show '{subject}', which is neither an actor, a class nor "
                "a component of the model.")
    if rule == "unknown-class":
        return (f"Unknown class: {subject}",
                f"{_plural(n, 'relationship or component', 'relationships or components')} point to the class "
                f"'{subject}', which the class model does not contain.")
    if rule == "unknown-component":
        return (f"Unknown component: {subject}",
                f"Connectors or deployment nodes refer to '{subject}', which is not a component of the model.")
    if rule == "unknown-method":
        cls, _, method = subject.partition(".")
        return (f"Missing method: {subject}()",
                f"{_plural(len(seqs) or n, 'sequence diagram')} call {method}() on {cls}, but {cls} has no such "
                "method. The generated code would not match the diagrams.")
    if rule == "unknown-use-case":
        return (f"Unknown use case: {subject}", f"Elements refer to the use case {subject}, which does not exist.")
    if rule == "unknown-requirement":
        return (f"Unknown requirement: {subject}",
                f"The design references {subject}, which is not in the requirements.")
    if rule.startswith("duplicate-"):
        return (f"Defined twice: {subject}",
                f"The {rule.removeprefix('duplicate-').replace('-', ' ')} '{subject}' appears more than once; "
                "traceability and code generation need one definition.")
    if rule == "missing-sequence":
        return (f"{_plural(n, 'use case')} without a sequence diagram",
                "These use cases realize a must requirement but no sequence diagram shows how. The design asks for at "
                "most five diagrams, so this is a note, not a defect.")
    if rule == "uncovered-requirement":
        return (f"{_plural(n, 'requirement')} not realized by a use case",
                "No use case delivers these functional requirements.")
    if rule == "unimplemented-requirement":
        return (f"{_plural(n, 'requirement')} without implementing class",
                "A use case covers these requirements, but no class or method lists them.")
    if rule == "unaddressed-requirement":
        return (f"{_plural(n, 'quality requirement')} not addressed",
                "No component or design decision states how these non-functional requirements are met.")
    if rule == "missing-multiplicity":
        return (f"{_plural(n, 'relationship')} without multiplicities", "Both ends of an association need one.")
    if rule == "class-without-component":
        return (f"{_plural(n, 'class', 'classes')} outside every component",
                "Each class should belong to exactly one component.")
    if rule == "class-in-several-components":
        return (f"Class in several components: {subject}", "A class should belong to exactly one component.")
    if rule == "undeployed-component":
        return (f"{_plural(n, 'component')} not deployed", "No deployment node runs these components.")
    if rule == "use-case-without-actor":
        return (f"{_plural(n, 'use case')} without an actor", "Every use case needs someone or something that starts it.")
    if rule == "naming":
        return (f"{_plural(n, 'naming issue')}", "Names become code identifiers; these break the naming conventions.")
    if rule.startswith("ai-review:"):
        message = items[0].message.strip()
        title = headline(message)
        # The title is the first sentence (never cut mid-word); the explanation is the complete finding, so nothing the
        # reviewer wrote is hidden behind a click.
        return (title, message if title != message else "")
    return (items[0].message, "")


def headline(message: str, limit: int = 120) -> str:
    """A short title from a finding: its first sentence, or the text up to a clause break, cut at a word if needed."""
    text = " ".join(message.split())
    m = re.search(r"(?<=[.!?])\s+(?=[A-Z])", text)
    first = text[:m.start()] if m else text
    if len(first) <= limit:
        return first.rstrip(".")
    for sep in ("; ", ", but ", " — ", " - ", ", "):
        cut = first.find(sep, 40)
        if 0 < cut <= limit:
            return first[:cut]
    return first[:limit].rsplit(" ", 1)[0] + "…"


# --- 2. Repairs ------------------------------------------------------------------------------------------------------


def _norm(name: str) -> str:
    return re.sub(r"[\s_\-]+", "", name).casefold()


def _unique_match(name: str, candidates: list[str]) -> str | None:
    hits = [c for c in candidates if _norm(c) == _norm(name) and c != name]
    return hits[0] if len(hits) == 1 else None


def propose_repairs(design: DesignModel, requirements: RequirementsDoc | None, findings: list[Finding],
                    previous: DesignModel | None = None, change_note: str = "") -> list[Repair]:
    """Repairs the evidence supports, for the given findings. Deterministic: same input, same repairs, same ids."""
    groups = {g.key: g for g in group_findings(findings, design)}
    actors = [a.name for a in design.actors]
    classes = [c.name for c in design.classes]
    components = [c.name for c in design.components]
    note = change_note.casefold()
    repairs: list[Repair] = []

    for group in groups.values():
        if group.rule in ("undefined-actor", "unknown-participant"):
            repair = _actor_repair(group, design, requirements, previous, note, actors, classes, components)
        elif group.rule == "unknown-class":
            repair = _rename_or_restore(group, design, previous, note, "classes", classes)
        elif group.rule == "unknown-component":
            repair = _rename_or_restore(group, design, previous, note, "components", components)
        elif group.rule == "unknown-method":
            repair = _method_repair(group, design)
        elif group.rule.startswith("duplicate-"):
            repair = _dedupe_repair(group, design)
        else:
            repair = None
        if repair:
            repairs.append(repair)
            group.repair_ids.append(repair.id)
    return repairs


def _refs_to(design: DesignModel, name: str) -> list[str]:
    """Elements that mention `name` as an actor, participant, class or component reference."""
    refs = [u.id for u in design.use_cases if name in u.actors]
    refs += [s.id for s in design.sequences
             if name in s.participants or any(name in (st.source, st.target) for st in s.steps)]
    refs += [f"class:{r.source}" for r in design.relationships if name in (r.source, r.target)]
    refs += [f"component:{c.name}" for c in design.components if name in c.classes]
    refs += [f"component:{c.source}" for c in design.connectors if name in (c.source, c.target)]
    refs += [f"node:{n.name}" for n in design.deployment if name in n.components]
    return list(dict.fromkeys(refs))


def _rename_changes(design: DesignModel, old: str, new: str) -> list[RepairChange]:
    return [RepairChange(element=ref, before=f"refers to '{old}'", after=f"refers to '{new}'")
            for ref in _refs_to(design, old)]


def _actor_repair(group: FindingGroup, design: DesignModel, requirements: RequirementsDoc | None,
                  previous: DesignModel | None, note: str, actors: list[str], classes: list[str],
                  components: list[str]) -> Repair | None:
    name = group.subject
    pool = actors if group.rule == "undefined-actor" else actors + classes + components
    match = _unique_match(name, pool)
    if match:
        return Repair(
            id=f"normalize:{name}->{match}", kind="normalize", title=f"Use the defined name '{match}'",
            explanation=f"'{name}' and the defined '{match}' differ only in spelling (case, spaces, hyphens or "
                        f"underscores). Every reference is changed to '{match}'.",
            evidence=f"'{match}' is the only defined name that matches '{name}'.", safe=True, group_keys=[group.key],
            changes=_rename_changes(design, name, match), touches=_refs_to(design, name),
            collection="names", name_from=name, name_to=match)

    old = next((a for a in previous.actors if a.name == name), None) if previous else None
    if old is not None:
        mentioned = name.casefold() in note
        return Repair(
            id=f"restore-actor:{name}", kind="restore", title=f"Restore the actor '{name}'",
            explanation=f"The previous design version defined the actor '{name}'. The latest revision removed it, "
                        f"but {_plural(len(_refs_to(design, name)), 'element')} still refer to it. Restoring the "
                        "definition reconnects them; nothing else changes.",
            evidence="Defined in the previous design version" + (
                "; the revision's change note mentions it, so the removal may be intended." if mentioned
                else "; the revision's change note does not mention removing it."),
            safe=not mentioned, group_keys=[group.key],
            changes=[RepairChange(element=f"actor:{name}", before="(missing)",
                                  after=f"{old.kind} actor: {old.description}")],
            touches=[f"actor:{name}"], collection="actors", name_to=name, payload=old.model_dump())

    if group.rule != "undefined-actor" or requirements is None:
        return None
    role = next((r for r in requirements.user_roles if _norm(r.name) == _norm(name)), None)
    if role is None:
        return None
    return Repair(
        id=f"add-actor:{name}", kind="add-actor", title=f"Add the actor '{name}' from the requirements",
        explanation=f"The requirements define the user role '{role.name}'. Adding it as a human actor makes the "
                    "use cases that name it consistent again.",
        evidence=f"User role '{role.name}' in the approved requirements. Whether it is a person (human) is assumed, so "
                 "this proposal needs your approval.",
        safe=False, group_keys=[group.key],
        changes=[RepairChange(element=f"actor:{name}", before="(missing)", after=f"human actor: {role.description}")],
        touches=[f"actor:{name}"], collection="actors", name_to=name,
        payload=Actor(name=name, kind="human", description=role.description).model_dump())


def _rename_or_restore(group: FindingGroup, design: DesignModel, previous: DesignModel | None, note: str,
                       collection: str, names: list[str]) -> Repair | None:
    name = group.subject
    label = "class" if collection == "classes" else "component"
    match = _unique_match(name, names)
    if match:
        return Repair(
            id=f"normalize:{name}->{match}", kind="normalize", title=f"Use the defined {label} name '{match}'",
            explanation=f"'{name}' and the {label} '{match}' differ only in spelling. Every reference is changed.",
            evidence=f"'{match}' is the only {label} that matches '{name}'.", safe=True, group_keys=[group.key],
            changes=_rename_changes(design, name, match), touches=_refs_to(design, name),
            collection="names", name_from=name, name_to=match)
    items = getattr(previous, collection) if previous else []
    old = next((x for x in items if x.name == name), None)
    if old is None:
        return None
    # Classes and components carry contracts (methods, deployment); the removal may have been intended, so restoring
    # one is always the developer's decision.
    return Repair(
        id=f"restore-{label}:{name}", kind="restore", title=f"Restore the {label} '{name}'",
        explanation=f"The previous design version had the {label} '{name}'. The latest revision removed it although "
                    f"{_plural(len(_refs_to(design, name)), 'element')} still refer to it. Restore it, or ask the "
                    "Architect to remove the remaining references instead.",
        evidence="Defined in the previous design version" + ("; the change note mentions it." if name.casefold() in note
                                                            else "."),
        safe=False, group_keys=[group.key],
        changes=[RepairChange(element=f"{label}:{name}", before="(missing)", after=f"restored from the previous version")],
        touches=[f"{label}:{name}"], collection=collection, name_to=name, payload=old.model_dump())


def _method_repair(group: FindingGroup, design: DesignModel) -> Repair | None:
    cls_name, _, method = group.subject.partition(".")
    cls = next((c for c in design.classes if c.name == cls_name), None)
    if cls is None:
        return None
    match = _unique_match(method, [m.name for m in cls.methods])
    if not match:
        return None
    seqs = [s.id for s in design.sequences
            if any(st.target == cls_name and method_name(st.text) == method for st in s.steps)]
    return Repair(
        id=f"normalize-method:{cls_name}.{method}->{match}", kind="normalize",
        title=f"Call {cls_name}.{match}()", explanation=f"The diagrams call {method}(), the class defines {match}(). "
        "Only the spelling differs; the calls are changed to the defined method.",
        evidence=f"{match} is the only method of {cls_name} that matches {method}.", safe=True, group_keys=[group.key],
        changes=[RepairChange(element=s, before=f"{cls_name}.{method}()", after=f"{cls_name}.{match}()") for s in seqs],
        touches=seqs, collection="methods", name_from=f"{cls_name}.{method}", name_to=match)


_DUP_COLLECTION = {"duplicate-class": ("classes", "name"), "duplicate-use-case": ("use_cases", "id"),
                   "duplicate-sequence": ("sequences", "id"), "duplicate-component": ("components", "name")}


def _dedupe_repair(group: FindingGroup, design: DesignModel) -> Repair | None:
    collection, field = _DUP_COLLECTION.get(group.rule, ("", ""))
    if not collection:
        return None
    copies = [x for x in getattr(design, collection) if getattr(x, field) == group.subject]
    if len(copies) < 2 or any(c != copies[0] for c in copies[1:]):
        return None  # copies that differ need a decision about which one is right
    return Repair(
        id=f"dedupe:{collection}:{group.subject}", kind="dedupe", title=f"Remove the identical copy of '{group.subject}'",
        explanation=f"'{group.subject}' is defined {len(copies)} times with exactly the same content. One definition "
                    "is kept.", evidence="All copies are identical.", safe=True, group_keys=[group.key],
        changes=[RepairChange(element=group.subject, before=f"{len(copies)} identical definitions", after="1 definition")],
        touches=[], collection=collection, name_to=group.subject)


# --- 3. Apply and verify ---------------------------------------------------------------------------------------------


def apply_repairs(design: DesignModel, repairs: list[Repair]) -> DesignModel:
    data = design.model_dump()
    for r in repairs:
        if r.kind == "normalize" and r.collection == "names":
            _rename(data, r.name_from, r.name_to)
        elif r.kind == "normalize" and r.collection == "methods":
            cls, _, method = r.name_from.partition(".")
            for seq in data["sequences"]:
                for step in seq["steps"]:
                    if step["target"] == cls and method_name(step["text"]) == method:
                        step["text"] = re.sub(rf"\b{re.escape(method)}\s*\(", f"{r.name_to}(", step["text"], count=1)
        elif r.kind in ("restore", "add-actor") and r.payload is not None:
            if not any(x["name"] == r.name_to for x in data[r.collection]):
                data[r.collection].append(r.payload)
        elif r.kind == "dedupe":
            field = "name" if r.collection in ("classes", "components") else "id"
            seen, kept = False, []
            for item in data[r.collection]:
                if item[field] == r.name_to:
                    if seen:
                        continue
                    seen = True
                kept.append(item)
            data[r.collection] = kept
    return DesignModel.model_validate(data)


def _rename(data: dict, old: str, new: str) -> None:
    def swap(values: list[str]) -> list[str]:
        return [new if v == old else v for v in values]

    for uc in data["use_cases"]:
        uc["actors"] = swap(uc["actors"])
    for seq in data["sequences"]:
        seq["participants"] = list(dict.fromkeys(swap(seq["participants"])))
        for step in seq["steps"]:
            step["source"] = new if step["source"] == old else step["source"]
            step["target"] = new if step["target"] == old else step["target"]
    for rel in data["relationships"]:
        rel["source"] = new if rel["source"] == old else rel["source"]
        rel["target"] = new if rel["target"] == old else rel["target"]
    for comp in data["components"]:
        comp["classes"] = swap(comp["classes"])
    for conn in data["connectors"]:
        conn["source"] = new if conn["source"] == old else conn["source"]
        conn["target"] = new if conn["target"] == old else conn["target"]
    for node in data["deployment"]:
        node["components"] = swap(node["components"])


class RepairCheck(BaseModel):
    ok: bool
    resolved: list[str]
    unresolved: list[str]
    new_blocking: list[str]
    unexpected_changes: list[str]
    findings: list[Finding]


def verify_repairs(before: DesignModel, after: DesignModel, requirements: RequirementsDoc,
                   repairs: list[Repair], old_findings: list[Finding]) -> RepairCheck:
    """Did the repairs resolve their groups, without new blocking problems or edits outside the announced elements?"""
    findings, _ = check_design(after, requirements)
    old_keys = {g.key for g in group_findings(old_findings)}
    new_groups = group_findings(findings)
    new_keys = {g.key for g in new_groups}
    targeted = {k for r in repairs for k in r.group_keys}
    allowed = {t for r in repairs for t in r.touches} | {c.element for r in repairs for c in r.changes}
    diff = design_diff(before, after)
    touched = diff["added"] + diff["changed"] + diff["removed"]
    dedupe_names = {r.name_to for r in repairs if r.kind == "dedupe"}
    unexpected = [t for t in touched if t not in allowed and t.split(":", 1)[-1] not in dedupe_names]
    new_blocking = [g.key for g in new_groups if g.severity == "error" and g.key not in old_keys]
    resolved = sorted(targeted - new_keys)
    unresolved = sorted(targeted & new_keys)
    return RepairCheck(ok=not unresolved and not new_blocking and not unexpected, resolved=resolved,
                       unresolved=unresolved, new_blocking=new_blocking, unexpected_changes=unexpected,
                       findings=findings)


def auto_repair(design: DesignModel, requirements: RequirementsDoc, previous: DesignModel | None = None,
                change_note: str = "") -> tuple[DesignModel, list[Repair]]:
    """Apply only the safe repairs, and only if verification passes. Returns the (possibly unchanged) design."""
    findings, _ = check_design(design, requirements)
    safe = [r for r in propose_repairs(design, requirements, findings, previous, change_note) if r.safe]
    if not safe:
        return design, []
    repaired = apply_repairs(design, safe)
    check = verify_repairs(design, repaired, requirements, safe, findings)
    if check.new_blocking or check.unexpected_changes:
        return design, []
    return repaired, safe


def assess(design: DesignModel, requirements: RequirementsDoc | None, findings: list[Finding],
           previous: DesignModel | None = None, change_note: str = "") -> DesignQuality:
    repairs = propose_repairs(design, requirements, findings, previous, change_note)
    groups = group_findings(findings, design)
    by_group: dict[str, list[str]] = {}
    for r in repairs:
        for k in r.group_keys:
            by_group.setdefault(k, []).append(r.id)
    for g in groups:
        g.repair_ids = by_group.get(g.key, [])
    blocking = [g for g in groups if g.severity == "error" and g.status != "accepted"]
    return DesignQuality(groups=groups, repairs=repairs,
                         blocking=sum(1 for f in findings if f.severity == "error" and f.status != "accepted"),
                         blocking_groups=len(blocking),
                         needs_judgement=[g.key for g in blocking if not g.repair_ids])


def fix_instruction(groups: list[FindingGroup]) -> str:
    """A targeted, compact instruction for the Architect: one line per root cause, not one per finding."""
    lines = ["Fix these design review problems. Each line is one root cause; change only the listed elements and "
             "leave every other element exactly as it is (return all actors, use cases, classes, sequences, "
             "components, connectors, deployment nodes and decisions)."]
    for g in groups:
        affected = ", ".join(g.elements[:12]) + (f" and {len(g.elements) - 12} more" if len(g.elements) > 12 else "")
        line = f"- {g.title}: {g.explanation}"
        if affected:
            line += f" Affected: {affected}."
        if g.suggestion:
            line += f" Suggested fix: {g.suggestion}"
        if g.source == "llm":
            line += f" Details: {g.messages[0]}"
        lines.append(line)
    return "\n".join(lines)
