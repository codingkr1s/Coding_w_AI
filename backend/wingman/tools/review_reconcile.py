"""Reconcile the findings of an AI design re-review with the earlier ones (deterministic, no AI).

AI reviews are not deterministic: a finding the new review does not repeat may have been fixed, or simply missed.
So "not reported again" is never "fixed". The rules:

  still_open   the new review reports the same problem: same category and the same elements, or a near-identical
               message. It keeps the earlier id (no duplicate, "Ask the Architect" keys stay valid).
  new          reported now, not before.
  superseded   not reported again, and every design element it named is gone from the current design: the thing it
               criticised no longer exists (requirement ids are not design elements and do not count).
  resolved     not reported again, and the reviewer's explicit re-check of this finding says resolved (an AI judgement,
               labelled as such).
  uncertain    not reported again, without a resolved verdict and with its elements still present: it stays visible
               for a human to check (an error is shown as a warning: neither hidden nor blocking by guesswork).
  still_open   (also) the explicit re-check says still open although the new list omits it: kept as it was.

Accepted findings (a developer decision with a reason) stay accepted unless their elements are gone (superseded).
"""

from __future__ import annotations

import difflib
import re

from ..models.design import DesignModel
from ..models.review import Finding

_REQ = re.compile(r"^REQ-\d+$")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", text.lower())).strip()


def _key(f: Finding) -> tuple[str, frozenset[str]]:
    return f.category, frozenset(e.strip().lower().removeprefix("class:") for e in f.elements)


def same_problem(a: Finding, b: Finding) -> bool:
    ka, kb = _key(a), _key(b)
    if ka[1] and ka == kb:
        return True
    return difflib.SequenceMatcher(None, _norm(a.message), _norm(b.message)).ratio() >= 0.72


def design_names(design: DesignModel) -> set[str]:
    names = {c.name for c in design.classes} | {u.id for u in design.use_cases} | {s.id for s in design.sequences}
    names |= {c.name for c in design.components} | {a.name for a in design.actors} | {d.id for d in design.decisions}
    names |= {n.name for n in design.deployment} | {f"{c.name}.{m.name}" for c in design.classes for m in c.methods}
    names |= {getattr(c, "name", "") for c in design.connectors if getattr(c, "name", "")}
    return {n.lower() for n in names if n}


def gone(f: Finding, names: set[str]) -> list[str]:
    """The design elements the finding names that no longer exist (empty if it names none, or any still exists)."""
    elements = [e for e in f.elements if not _REQ.match(e.strip())]
    if not elements:
        return []
    missing = [e for e in elements if e.strip().lower().removeprefix("class:") not in names]
    return missing if len(missing) == len(elements) else []


def reconcile(previous: list[Finding], new: list[Finding], verdicts: dict[str, tuple[str, str]], design: DesignModel,
              version: int) -> tuple[list[Finding], list[Finding], dict[str, int]]:
    """(current AI findings, closed findings, counts). `previous`/`new`: AI findings only."""
    names = design_names(design)
    current: list[Finding] = []
    closed: list[Finding] = []
    unmatched = list(new)
    counts = {k: 0 for k in ("still_open", "new", "uncertain", "resolved", "superseded")}
    for p in previous:
        first = p.first_design_version or version
        match = next((n for n in unmatched if same_problem(p, n)), None)
        verdict, why = verdicts.get(p.id, ("", ""))
        if match is not None:
            unmatched.remove(match)
            keep_status = "accepted" if p.status == "accepted" else "open"
            current.append(match.model_copy(update={
                "id": p.id, "status": keep_status, "reconciliation": "still_open", "first_design_version": first,
                "status_note": (p.status_note if keep_status == "accepted" else
                                f"Still reported by the AI review of design v{version} (first reported for v{first}).")}))
            counts["still_open"] += 1
            continue
        missing = gone(p, names)
        if missing:
            closed.append(p.model_copy(update={"reconciliation": "superseded", "first_design_version": first,
                                               "status_note": f"Superseded: {', '.join(missing)} no longer exist in design v{version}."}))
            counts["superseded"] += 1
        elif p.status == "accepted":
            current.append(p.model_copy(update={"first_design_version": first}))
        elif verdict == "resolved":
            closed.append(p.model_copy(update={"reconciliation": "resolved", "first_design_version": first,
                                               "status_note": f"Resolved according to the AI re-review of design v{version}"
                                                              + (f": {why}" if why else ".") + " (an AI judgement, not a proof)"}))
            counts["resolved"] += 1
        elif verdict == "still_open":
            current.append(p.model_copy(update={"status": "open", "reconciliation": "still_open", "first_design_version": first,
                                                "status_note": f"Still open according to the AI re-review of design v{version}"
                                                               + (f": {why}" if why else ".")}))
            counts["still_open"] += 1
        else:
            current.append(p.model_copy(update={
                "status": "uncertain", "reconciliation": "uncertain", "first_design_version": first,
                "severity": "warning" if p.severity == "error" else p.severity,
                "status_note": f"Not reported again by the AI review of design v{version}, and not confirmed resolved. "
                               "Check it yourself, or accept it with a reason."}))
            counts["uncertain"] += 1
    taken = {f.id for f in current}
    n = 1
    for f in unmatched:
        if any(same_problem(f, c) for c in current):      # the new review repeated itself
            continue
        while f"L-{n}" in taken:
            n += 1
        taken.add(f"L-{n}")
        current.append(f.model_copy(update={"id": f"L-{n}", "reconciliation": "new", "first_design_version": version,
                                            "status": "open", "status_note": f"New in the AI review of design v{version}."}))
        counts["new"] += 1
    return current, closed, counts
