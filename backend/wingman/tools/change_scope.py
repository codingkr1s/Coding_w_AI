"""What a change actually did, deterministically: the kind of each code edit, the scope buckets, and the outcome.

Three questions the Change Studio answers without a model:

1. What kind of edit is each file change?  (`categorize`)
       behaviour   a function or method body changed, or code was added/removed
       structure   a signature, class or base changed (classes/methods added or removed)
       metadata    only docstrings or traceability annotations ("[wingman: ... REQ-25]") changed
       comments    only comments or formatting: the Python syntax tree is identical
       tests       a test module
       config      requirements.txt, YAML, TOML, ...  (docs: Markdown, text)
   Substantive changes (behaviour, structure) are listed first in the review; metadata is grouped, never hidden.

2. What is in scope?  (`scope`)
       modified    files the change writes (or wrote)
       review      requirement/design elements the proposal adds or changes (they become authoritative on approval)
       direct      artefacts linked to those by one stored link: inspect them, they are not changed
       indirect    reachable through longer paths (bounded): possibly affected, not certain
   A graph neighbour is never reported as "modified".

3. What does the evidence say after it?  (`outcome`)
       verified_by_tests / reused_evidence / verified_structurally / unverified_behaviour / partially_verified /
       stale / failed / applied
   Fresh test runs, reused evidence (identical syntax tree) and structural checks are kept apart.
"""

from __future__ import annotations

import ast
import re
from typing import Any

TRACE_TAG = re.compile(r"\[wingman:[^\]]*\]")
ORDER = {"behaviour": 0, "structure": 1, "tests": 2, "config": 3, "metadata": 4, "docs": 5, "comments": 6}
LABEL = {"behaviour": "Behaviour", "structure": "Structure", "tests": "Tests", "config": "Configuration",
         "metadata": "Metadata & traceability", "docs": "Documentation", "comments": "Comments / formatting"}


def _strip_docstrings(tree: ast.AST) -> ast.AST:
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                    and isinstance(body[0].value.value, str):
                node.body = body[1:] or [ast.Pass()]
    return tree


def _symbols(tree: ast.AST) -> dict[str, tuple[str, str]]:
    """qualified name -> (signature, body dump without docstrings) for every class and function."""
    out: dict[str, tuple[str, str]] = {}

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + child.name
                sig = ast.dump(child.args) + (ast.dump(child.returns) if child.returns else "")
                out[name] = (sig, ast.dump(ast.Module(body=child.body, type_ignores=[])))
                visit(child, name + ".")
            elif isinstance(child, ast.ClassDef):
                name = prefix + child.name
                out[name] = ("class(" + ",".join(ast.dump(b) for b in child.bases) + ")", "")
                visit(child, name + ".")
    visit(tree, "")
    return out


def _requirement_tags(text: str) -> set[str]:
    return {rid for tag in TRACE_TAG.findall(text) for rid in re.findall(r"REQ-\d+", tag)}


def categorize(path: str, before: str | None, after: str | None) -> dict[str, Any]:
    """{category, label, summary, flags} for one file change. Deterministic; never claims more than the AST shows."""
    def result(category: str, summary: str, flags: list[str] | None = None) -> dict[str, Any]:
        return {"category": category, "label": LABEL[category], "summary": summary, "flags": flags or [category]}

    if path.startswith("tests/") or "/tests/" in path:
        return result("tests", "new test module" if before is None else "test code changed")
    if not path.endswith(".py"):
        if path.lower().endswith((".html", ".htm", ".j2", ".jinja", ".jinja2", ".js", ".mjs", ".ts", ".tsx", ".jsx",
                                  ".vue", ".svelte")):
            return result("behaviour", "user-interface file" + (" added" if before is None else " changed"))
        if path.endswith((".md", ".rst", ".txt")) and path != "requirements.txt":
            return result("docs", "documentation text")
        return result("config", "configuration file" + (" added" if before is None else " changed"))
    if before is None or after is None:
        return result("behaviour", "new module" if before is None else "module removed")
    try:
        old_tree, new_tree = ast.parse(before), ast.parse(after)
    except SyntaxError:
        return result("behaviour", "the file does not parse; treated as a behaviour change")
    if ast.dump(old_tree) == ast.dump(new_tree):
        return result("comments", "only comments or formatting changed (identical syntax tree)")
    old_s, new_s = _symbols(_strip_docstrings(old_tree)), _symbols(_strip_docstrings(new_tree))
    added = sorted(set(new_s) - set(old_s))
    removed = sorted(set(old_s) - set(new_s))
    signature = sorted(n for n in set(old_s) & set(new_s) if old_s[n][0] != new_s[n][0])
    bodies = sorted(n for n in set(old_s) & set(new_s) if old_s[n][0] == new_s[n][0] and old_s[n][1] != new_s[n][1]
                    and not any(n.startswith(o + ".") for o in set(old_s) & set(new_s) if o != n and old_s[o][1] != new_s[o][1]))
    tags = sorted(_requirement_tags(after) - _requirement_tags(before), key=lambda r: int(r.split("-")[1]))
    flags = []
    parts = []
    if bodies:
        flags.append("behaviour")
        parts.append("changed " + ", ".join(bodies[:5]) + ("…" if len(bodies) > 5 else ""))
    if added or removed or signature:
        flags.append("structure")
        if added:
            parts.append("added " + ", ".join(added[:5]))
        if removed:
            parts.append("removed " + ", ".join(removed[:5]))
        if signature:
            parts.append("signature of " + ", ".join(signature[:5]))
    module_level = ast.dump(_strip_docstrings(ast.parse(before))) != ast.dump(_strip_docstrings(ast.parse(after)))
    if not flags and module_level:
        flags.append("behaviour")
        parts.append("module-level code changed")
    if tags or not flags:
        flags.append("metadata")
        parts.append("traceability: " + ", ".join(tags) + " added" if tags else "docstrings or annotations only")
    category = min(flags, key=lambda f: ORDER[f])
    return result(category, "; ".join(parts), flags)


LIMIT_RE = re.compile(
    r"\b(?P<op>less than|fewer than|more than|greater than|at least|at most|no more than|no later than|within|up to|before|after)"
    r"\s+(?P<n>\d+(?:[.,]\d+)?)\s*(?P<unit>minutes?|hours?|days?|weeks?|months?|years?|characters?|items?|bookings?|%|percent)?",
    re.I)


def boundary_hints(requirements: list[Any]) -> list[str]:
    """Deterministic test hints for rules with a numeric limit ("less than 24 hours before the start"): the boundary
    itself, both sides of it, the rejection message, and that a rejected operation changes no stored state."""
    hints = []
    for r in requirements:
        text = " ".join([r.statement, *r.acceptance_criteria])
        for m in LIMIT_RE.finditer(text):
            n, unit = m.group("n"), (m.group("unit") or "").lower()
            value = f"{n} {unit}".strip()
            hints.append(f"{r.id}: the rule “{m.group(0).strip()}” — test just inside the limit, exactly at {value}, and just "
                         f"outside it; assert the rejection message for the rejected side; assert that a rejected operation "
                         "leaves the stored data unchanged; keep one test showing the behaviour outside the rule is unchanged.")
            break
    return hints


def scope(plan: Any, deploy_files: set[str], max_indirect: int = 40) -> dict[str, Any]:
    """The four buckets of a plan. `modified` are the files the change writes; never inferred from the graph."""
    modified = [c.path for c in plan.code_changes] or [p for p in plan.affected_files if p in written_paths(plan)]
    proposed = [r for d in (plan.requirements_diff, plan.design_diff) for k in ("added", "changed", "removed") for r in d.get(k, [])]
    review = list(dict.fromkeys([*proposed, *(i.id for i in plan.impact if i.relation == "confirmed")]))
    direct = [i.id for i in plan.impact if i.relation == "direct" and i.id not in review
              and i.id.removeprefix("file:") not in modified and i.id.removeprefix("file:") not in deploy_files]
    indirect = [i.id for i in plan.impact if i.relation == "inferred" and i.id.removeprefix("file:") not in deploy_files]
    files_to_inspect = [p for p in plan.affected_files if p not in modified and p not in deploy_files]
    return {
        "modified": modified,
        "review": review,
        "direct": direct,
        "indirect": indirect[:max_indirect],
        "indirect_total": len(indirect),
        "files_to_inspect": files_to_inspect,
        "note": "Modified = files this change writes. Review = requirement and design elements it adds or changes. "
                "Direct = linked by one stored link: inspect, not changed. Indirect = reachable through longer paths: "
                "possibly affected, not certain.",
    }


def written_paths(plan: Any) -> set[str]:
    return set(plan.snapshot.files) if plan.snapshot else set()


def is_trivial(categories: list[dict[str, Any]]) -> bool:
    """Only comments, formatting, docstrings or annotations: no behaviour or structure to trace in the Blueprint."""
    return bool(categories) and all(c["category"] in ("comments", "metadata", "docs") for c in categories)


def outcome(plan: Any, evidence_valid_now: bool | None) -> dict[str, str]:
    """One honest status for a finished change. `evidence_valid_now`: is the test run the verification used still valid
    for the current code (tools/evidence.py)? None = unknown."""
    v = plan.verification
    if plan.status == "restored":
        return {"state": "restored", "label": "Restored", "detail": "The state before the change was restored."}
    if plan.status in ("failed",) and plan.applied:
        return {"state": "failed", "label": "Failed (partly applied)", "detail": "Written before the failure: "
                + ", ".join(plan.applied) + ". Restore the change to return to the state before it."}
    if v is None:
        return {"state": "applied" if plan.applied else "none", "label": "Applied" if plan.applied else "",
                "detail": "Applied; nothing was verified." if plan.applied else ""}
    failing = v.failed + v.errors
    new_failures = [t for t in v.failing_tests if t not in v.preexisting_failures]
    if plan.status == "verification_failed" or new_failures or v.files_mismatch or v.structural_differences:
        return {"state": "failed", "label": "Verification failed",
                "detail": (f"{len(new_failures)} new test failure(s). " if new_failures else "")
                + (f"{v.structural_differences} structural difference(s). " if v.structural_differences else "")
                + (f"Not the approved text: {', '.join(v.files_mismatch)}." if v.files_mismatch else "")}
    if evidence_valid_now is False:
        return {"state": "stale", "label": "Verification stale",
                "detail": f"The evidence is for code v{v.code_version}; files the tests depend on changed since."}
    evidence = getattr(v, "evidence", "") or ("executed" if v.tests_ran else "not_run")
    if evidence == "executed" and v.tests_ran and failing and not new_failures:
        return {"state": "partially_verified", "label": "Partially verified",
                "detail": f"The tests ran after the change: {v.passed} passed; {failing} were already failing before it."}
    if evidence == "executed" and v.tests_ran:
        linked = [r for r, s in v.affected_requirements.items() if s == "verified"]
        unverified = [r for r, s in v.affected_requirements.items() if s != "verified"]
        if unverified:
            return {"state": "partially_verified", "label": "Partially verified",
                    "detail": f"The tests ran after the change ({v.passed} passed), but {', '.join(unverified)} "
                              "has no passing test of its own."}
        untested = getattr(v, "untested_symbols", []) or []
        if untested:
            # The existing suite still passes (no regression), but nothing exercises what the change added.
            return {"state": "regression_passed", "label": "Regression passed · new behaviour untested",
                    "detail": f"The regression suite ran after the change on code v{v.code_version}: {v.passed} passed. "
                              f"No test refers to {', '.join(untested)}, so that new behaviour is not evidenced; "
                              "add a requirement or a test for it."}
        return {"state": "verified_by_tests", "label": "Verified by tests",
                "detail": f"The tests ran after the change on code v{v.code_version}: {v.passed} passed"
                          + (f"; {', '.join(linked)} verified by its own tests." if linked else ".")}
    if evidence == "reused":
        return {"state": "reused_evidence", "label": "Applied · evidence reused",
                "detail": getattr(v, "evidence_note", "") or "The tests were not re-run: the change did not alter the "
                          "Python syntax tree, so the previous passing run still applies."}
    if v.files_checked:
        return {"state": "verified_structurally", "label": "Applied · checked on disk",
                "detail": "The approved text is on disk; behaviour was not evidenced by a test run."}
    return {"state": "unverified_behaviour", "label": "Applied · behaviour unverified",
            "detail": v.note or "No test ran after the change, so its behaviour is not evidenced."}
