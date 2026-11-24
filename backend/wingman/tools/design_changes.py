"""Human-readable comparison of two design (or requirements) versions, computed from the structured models.

Every sentence is derived from a field-by-field comparison: what was added, removed or changed, with the old and new
values. Nothing is interpreted ("validation moved because ...") unless the data says it; requirements that motivated
a change are the ones the changed element lists or gained. Raw before/after JSON stays available as technical detail.
"""

from __future__ import annotations

import difflib
from typing import Any

from ..models.design import DesignModel
from ..models.requirements import RequirementsDoc


def _sig(m: Any) -> str:
    return f"{m.name}({', '.join(f'{p.name}: {p.type}' for p in m.parameters)}) -> {m.returns}"


def _step(s: Any) -> str:
    if s.kind in ("alt", "else", "opt", "loop"):
        return f"[{s.kind} {s.text}]".strip()
    if s.kind == "end":
        return "[end]"
    if s.kind == "note":
        return f"note on {s.source}: {s.text}"
    arrow = {"call": "→", "return": "⇠", "async": "⇢", "create": "→ «create»"}.get(s.kind, "→")
    return f"{s.source} {arrow} {s.target}: {s.text}"


def _list_change(label: str, old: list[str], new: list[str]) -> str | None:
    added, removed = [x for x in new if x not in old], [x for x in old if x not in new]
    if not added and not removed:
        return None
    parts = []
    if added:
        parts.append("+" + ", +".join(added))
    if removed:
        parts.append("−" + ", −".join(removed))
    return f"{label}: {' '.join(parts)}"


def _text_change(label: str, old: str, new: str) -> str | None:
    if old == new:
        return None
    return f"{label} changed: “{_clip(old)}” → “{_clip(new)}”" if old and new else f"{label} {'set to “' + _clip(new) + '”' if new else 'cleared'}"


def _clip(text: str, n: int = 140) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _class_changes(o: Any, n: Any) -> list[str]:
    out = []
    if o.kind != n.kind:
        out.append(f"kind {o.kind} → {n.kind}")
    oa, na = {a.name: a for a in o.attributes}, {a.name: a for a in n.attributes}
    for name in na.keys() - oa.keys():
        out.append(f"attribute added: {name}: {na[name].type}")
    for name in oa.keys() - na.keys():
        out.append(f"attribute removed: {name}")
    for name in oa.keys() & na.keys():
        if oa[name].type != na[name].type:
            out.append(f"attribute {name}: type {oa[name].type} → {na[name].type}")
        if oa[name].visibility != na[name].visibility:
            out.append(f"attribute {name}: {oa[name].visibility} → {na[name].visibility}")
    om, nm = {m.name: m for m in o.methods}, {m.name: m for m in n.methods}
    for name in sorted(nm.keys() - om.keys()):
        out.append(f"method added: {_sig(nm[name])}")
    for name in sorted(om.keys() - nm.keys()):
        out.append(f"method removed: {_sig(om[name])}")
    for name in sorted(om.keys() & nm.keys()):
        a, b = om[name], nm[name]
        if _sig(a) != _sig(b):
            out.append(f"method signature: {_sig(a)} → {_sig(b)}")
        if a.description != b.description:
            out.append(f"method {name}: description changed: “{_clip(a.description)}” → “{_clip(b.description)}”")
        if r := _list_change(f"method {name} requirements", a.requirement_ids, b.requirement_ids):
            out.append(r)
    if r := _list_change("enum values", o.enum_values, n.enum_values):
        out.append(r)
    if r := _list_change("requirements", o.requirement_ids, n.requirement_ids):
        out.append(r)
    if t := _text_change("description", o.description, n.description):
        out.append(t)
    return out


def _sequence_changes(o: Any, n: Any) -> list[str]:
    out = []
    if t := _text_change("title", o.title, n.title):
        out.append(t)
    if r := _list_change("participants", o.participants, n.participants):
        out.append(r)
    if r := _list_change("use cases", o.use_case_ids, n.use_case_ids):
        out.append(r)
    a, b = [_step(s) for s in o.steps], [_step(s) for s in n.steps]
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if tag == "replace" and i2 - i1 == j2 - j1:
            for k in range(i2 - i1):
                out.append(f"step {i1 + k + 1} changed: {a[i1 + k]}  ⟶  {b[j1 + k]}")
        else:
            for k in range(i1, i2):
                out.append(f"step {k + 1} removed: {a[k]}")
            for k in range(j1, j2):
                out.append(f"step {k + 1} added: {b[k]}")
    return out


def _generic(o: Any, n: Any) -> list[str]:
    out = []
    for field in type(n).model_fields:
        a, b = getattr(o, field), getattr(n, field)
        if a == b:
            continue
        if isinstance(a, list) and all(isinstance(x, str) for x in a + b):
            if r := _list_change(field.replace("_", " "), a, b):
                out.append(r)
        elif isinstance(a, str):
            if t := _text_change(field.replace("_", " "), a, b):
                out.append(t)
        else:
            out.append(f"{field.replace('_', ' ')} changed")
    return out


def _requirements_of(element: Any) -> list[str]:
    ids = list(getattr(element, "requirement_ids", []) or [])
    for m in getattr(element, "methods", []) or []:
        ids += [r for r in m.requirement_ids if r not in ids]
    return ids


def design_changes(old: DesignModel, new: DesignModel) -> list[dict[str, Any]]:
    """One entry per added, removed or changed element: {ref, kind, change, title, changes[], requirements[]}."""
    from .docs import _elements
    eo, en = _elements(old), _elements(new)
    out = []

    def label(ref: str, el: Any) -> str:
        name = getattr(el, "name", None) or getattr(el, "title", None) or ""
        if ":" in ref:
            kind, ident = ref.split(":", 1)
            return f"{ {'node': 'deployment node'}.get(kind, kind)} {ident}"
        return f"{ref} {name}".strip()

    for ref in en:
        if ref not in eo:
            el = en[ref]
            details = ([f"method: {_sig(m)}" for m in getattr(el, "methods", [])]
                       + [f"attribute: {a.name}: {a.type}" for a in getattr(el, "attributes", [])]
                       + ([f"step {i + 1}: {_step(s)}" for i, s in enumerate(el.steps)] if hasattr(el, "steps") else [])
                       + ([f"decision: {_clip(el.decision)}"] if hasattr(el, "decision") else []))
            out.append({"ref": ref, "kind": ref.split(":")[0] if ":" in ref else ref.split("-")[0], "change": "added",
                        "title": f"Added {label(ref, el)}", "changes": details[:12], "requirements": _requirements_of(el)})
    for ref in eo:
        if ref not in en:
            out.append({"ref": ref, "kind": ref.split(":")[0] if ":" in ref else ref.split("-")[0], "change": "removed",
                        "title": f"Removed {label(ref, eo[ref])}", "changes": [], "requirements": _requirements_of(eo[ref])})
    for ref in en:
        if ref in eo and en[ref] != eo[ref]:
            o, n = eo[ref], en[ref]
            if ref.startswith("class:"):
                changes = _class_changes(o, n)
            elif ref.startswith("SEQ-"):
                changes = _sequence_changes(o, n)
            else:
                changes = _generic(o, n)
            gained = [r for r in _requirements_of(n) if r not in _requirements_of(o)]
            out.append({"ref": ref, "kind": ref.split(":")[0] if ":" in ref else ref.split("-")[0], "change": "changed",
                        "title": f"Changed {label(ref, n)}", "changes": changes or ["details changed (see technical diff)"],
                        "requirements": gained or _requirements_of(n)})
    rel = lambda d: {f"{r.source} —{r.kind}→ {r.target}" + (f" ({r.label})" if r.label else "") for r in d.relationships}  # noqa: E731
    for r in sorted(rel(new) - rel(old)):
        out.append({"ref": "relationship", "kind": "relationship", "change": "added", "title": f"Relationship added: {r}",
                    "changes": [], "requirements": []})
    for r in sorted(rel(old) - rel(new)):
        out.append({"ref": "relationship", "kind": "relationship", "change": "removed", "title": f"Relationship removed: {r}",
                    "changes": [], "requirements": []})
    order = {"added": 0, "changed": 1, "removed": 2}
    return sorted(out, key=lambda c: (order[c["change"]], c["ref"]))


def requirement_changes(old: RequirementsDoc, new: RequirementsDoc) -> list[dict[str, Any]]:
    eo, en = {r.id: r for r in old.requirements}, {r.id: r for r in new.requirements}
    out = []
    for rid, r in en.items():
        if rid not in eo:
            out.append({"ref": rid, "kind": "requirement", "change": "added", "title": f"Added {rid} {r.title}",
                        "changes": [f"statement: {_clip(r.statement, 240)}"] + [f"criterion {i + 1}: {_clip(c)}" for i, c in
                                                                              enumerate(r.acceptance_criteria)],
                        "requirements": [rid]})
    for rid, r in eo.items():
        if rid not in en:
            out.append({"ref": rid, "kind": "requirement", "change": "removed", "title": f"Removed {rid} {r.title}",
                        "changes": [], "requirements": [rid]})
    for rid in en.keys() & eo.keys():
        o, n = eo[rid], en[rid]
        if o == n:
            continue
        changes = [c for c in (_text_change("title", o.title, n.title), _text_change("statement", o.statement, n.statement),
                               None if o.priority == n.priority else f"priority {o.priority} → {n.priority}",
                               None if o.type == n.type else f"type {o.type} → {n.type}") if c]
        a, b = o.acceptance_criteria, n.acceptance_criteria
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
            if tag == "equal":
                continue
            for k in range(i1, i2):
                changes.append(f"criterion {k + 1} removed: {_clip(a[k])}")
            for k in range(j1, j2):
                changes.append(f"criterion {k + 1} added: {_clip(b[k])}")
        out.append({"ref": rid, "kind": "requirement", "change": "changed", "title": f"Changed {rid} {n.title}",
                    "changes": changes or ["details changed (see technical diff)"], "requirements": [rid]})
    order = {"added": 0, "changed": 1, "removed": 2}
    return sorted(out, key=lambda c: (order[c["change"]], int(c["ref"].split("-")[1]) if c["ref"].split("-")[-1].isdigit() else 0))
