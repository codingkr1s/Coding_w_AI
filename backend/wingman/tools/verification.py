"""Deterministic verification views: per-requirement evidence and architecture fitness checks.

Nothing here runs an LLM or executes code. Inputs are the stored artefacts (requirements, design, code manifest,
the last test report, the deployment report) plus the source files read from disk.
"""

from __future__ import annotations

import ast
from typing import Any

from ..models.code import CodeManifest, DeployReport, DriftReport, TestReport
from ..models.design import DesignModel
from ..models.requirements import RequirementsDoc
from ..models.verification import FitnessCheck
from .codegen import LAYERS, package_name, plan_layers
from .failures import outcome_status
from .preflight import analyse as analyse_dependencies, local_roots
from .drift import compare_design_code, parse_sources
from .pyast import requirement_markers


def requirement_rows(requirements: RequirementsDoc | None, manifest: CodeManifest | None, sources: dict[str, str],
                     report: TestReport | None, code_version: int) -> list[dict[str, Any]]:
    """One row per requirement with its linked tests and what the latest run says about them.

    Status:
      verified   - linked tests exist, all ran in the latest run on the CURRENT code version and passed
      failing    - at least one linked test ran and failed (assertion or application error) in that run
      blocked    - linked tests could not run (missing dependency, broken fixture): no behavioural evidence either way
      stale      - the latest run is older than the current code (re-run the tests)
      not_run    - linked tests exist but no run covered them
      unverified - no test is linked (a linked test is necessary, not sufficient, evidence)
      n/a        - non-functional requirement without a test (often not testable in code)
    """
    if requirements is None:
        return []
    linked: dict[str, list[str]] = {}
    if manifest is not None:
        for f in manifest.files:
            if f.kind == "test" and f.path in sources:
                for name, rids in requirement_markers(sources[f.path]).items():
                    for rid in rids:
                        linked.setdefault(rid, []).append(f"{f.path}::{name}")
    cases_by_req: dict[str, list[Any]] = {}
    for case in report.cases if report else []:
        for rid in case.requirement_ids:
            cases_by_req.setdefault(rid, []).append(case)
    current = report is not None and report.code_version == code_version
    local = local_roots(list(sources))
    rows = []
    for req in requirements.requirements:
        tests = sorted(linked.get(req.id, []))
        cases = cases_by_req.get(req.id, [])
        if not tests:
            status = "unverified" if req.type == "functional" else "n/a"
        elif not cases:
            status = "not_run"
        elif not current:
            status = "stale"
        else:
            status = outcome_status(cases, local)
        rows.append({
            "id": req.id, "title": req.title, "type": req.type, "priority": req.priority,
            "criteria": req.acceptance_criteria, "tests": tests,
            "results": [{"id": c.id, "name": c.name, "outcome": c.outcome, "message": c.message[:300]} for c in cases],
            "passed": sum(c.outcome == "passed" for c in cases), "failed": sum(c.outcome in ("failed", "error") for c in cases),
            "status": status,
            # fewer tests than acceptance criteria: some criteria are probably not exercised
            "thin": bool(tests) and len(tests) < len(req.acceptance_criteria),
            "run_code_version": report.code_version if report else None,
        })
    return rows


def _imports(source: str) -> list[tuple[str, int]]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            out.append((node.module, node.lineno))
        elif isinstance(node, ast.Import):
            out += [(a.name, node.lineno) for a in node.names]
    return out


def fitness_checks(design: DesignModel | None, manifest: CodeManifest | None, sources: dict[str, str],
                   deploy: DeployReport | None, drift: DriftReport | None, code_version: int) -> list[FitnessCheck]:
    if design is None or manifest is None:
        return [FitnessCheck(id="F0", title="Architecture fitness", status="not_run", detail="No generated code yet.")]
    pkg = package_name(design)
    src = {p: t for p, t in sources.items() if p.endswith(".py") and not p.startswith("tests/")}
    modules = parse_sources(src)
    items = compare_design_code(design, modules, set(manifest.known_extras))
    checks: list[FitnessCheck] = []

    def add(cid: str, title: str, bad: list[str], detail_ok: str, warn: bool = False) -> None:
        checks.append(FitnessCheck(id=cid, title=title, status=("warning" if warn else "failed") if bad else "passed",
                                   detail=f"{len(bad)} problem(s)" if bad else detail_ok, items=bad[:20]))

    syntax = [i.detail for i in items if i.kind == "syntax_error"]
    add("F1", "Every module parses", syntax, f"{len(modules)} module(s) parse")
    add("F2", "Every designed class exists", [i.detail for i in items if i.kind == "missing_class"],
        f"{sum(c.kind != 'external' for c in design.classes)} class(es) found")
    add("F3", "Every designed method exists", [i.detail for i in items if i.kind == "missing_method"],
        f"{sum(len(c.methods) for c in design.classes)} method(s) found")
    add("F4", "Signatures match the design", [f"{i.element}: design {i.design} / code {i.code}" for i in items
                                              if i.kind == "signature_changed"], "parameter names and types agree",
        warn=all(i.severity != "error" for i in items if i.kind == "signature_changed"))
    add("F5", "Inheritance and enums match", [i.detail for i in items if i.kind in ("base_changed", "enum_changed")],
        "bases and enum values agree", warn=True)

    # Layer rule: dependencies only point downwards (models <- repositories/adapters <- services <- controllers).
    rank = {layer: n for n, (layer, _, _) in enumerate(LAYERS)}
    rank["adapters"] = rank["repositories"]  # same level
    violations = []
    for plan in plan_layers(design):
        text = src.get(plan.path)
        if text is None:
            continue
        for module, line in _imports(text):
            if not module.startswith(pkg + "."):
                continue
            target = module.split(".")[1]
            if target in rank and rank[target] > rank[plan.layer]:
                violations.append(f"{plan.path}:{line} imports {module} (a higher layer)")
    add("F6", "Layer boundaries respected", violations, "imports only point to lower layers")

    unresolved = []
    for path, text in src.items():
        for module, line in _imports(text):
            if module.startswith(pkg + ".") or module == pkg:
                rel = module.replace(".", "/")
                if f"{rel}.py" not in src and f"{rel}/__init__.py" not in src:
                    unresolved.append(f"{path}:{line} imports {module}, which does not exist")
    # Third-party imports must be declared in requirements.txt: tests (project environment) and deployment install
    # exactly that file. Whether the environment has them installed is the test preflight's job.
    static = analyse_dependencies(src, list(sources), sources.get("requirements.txt", ""), None)
    undeclared = [i.detail for i in static.issues if i.kind in ("not_declared", "unresolved")]
    add("F7", "Imports resolve", unresolved + undeclared,
        "all package imports exist; third-party imports are declared in requirements.txt")

    entry = manifest.entrypoint.split(":")[0].replace(".", "/") if manifest.entrypoint else ""
    entry_ok = bool(entry) and (f"{entry}.py" in src or f"{entry}/__init__.py" in src or f"{entry}/__main__.py" in src)
    checks.append(FitnessCheck(id="F8", title="Entry point exists", status="passed" if entry_ok else "failed",
                               detail=manifest.entrypoint or "no entry point recorded"))

    if deploy is None or deploy.spec is None:
        checks.append(FitnessCheck(id="F9", title="Deployment validated for this code", status="not_run",
                                   detail="No deployment files yet."))
    elif not deploy.verified:
        checks.append(FitnessCheck(id="F9", title="Deployment validated for this code", status="not_run" if not any(
            c.status == "failed" for c in deploy.checks) else "failed",
            detail="The container has not been built and started successfully.",
            items=[f"{c.name}: {c.status}" for c in deploy.checks if c.status != "passed"]))
    elif deploy.code_version != code_version:
        checks.append(FitnessCheck(id="F9", title="Deployment validated for this code", status="warning",
                                   detail=f"Validated for code v{deploy.code_version}; the code is now v{code_version}. "
                                          "Validate again."))
    else:
        checks.append(FitnessCheck(id="F9", title="Deployment validated for this code", status="passed",
                                   detail=f"Built, started and answered for code v{code_version}."))
    if drift is not None and drift.edited_files:
        checks.append(FitnessCheck(id="F10", title="No unreconciled hand edits", status="warning",
                                   detail="Files edited outside Wingman's change flow.", items=drift.edited_files))
    for check in checks:
        expected, basis, screen, action = FITNESS_DEFINITIONS.get(check.id, ("", "", "", ""))
        check.expected, check.screen = expected, screen
        check.basis = basis.format(code=f"code v{code_version}", design="the current design")
        check.action = "" if check.status == "passed" else action
    return checks


# id -> (what must hold, what it is computed from, screen that resolves it, what to do when it fails)
FITNESS_DEFINITIONS = {
    "F0": ("Code has been generated", "the code manifest", "code", "Generate the code."),
    "F1": ("Every generated Python module parses", "AST parse of every source file of {code}", "code",
           "Open the file named in the problem and fix the syntax error."),
    "F2": ("Every class of the design exists in the code", "{design} vs AST classes of {code}", "maintenance",
           "Reconcile design and code (Maintenance), or regenerate the missing class."),
    "F3": ("Every designed method exists", "{design} vs AST methods of {code}", "maintenance",
           "Reconcile design and code (Maintenance)."),
    "F4": ("Parameter names and types match the design", "{design} vs AST signatures of {code}", "maintenance",
           "Accept the code's signature into the design, or change the code back."),
    "F5": ("Base classes and enum values match the design", "{design} vs AST of {code}", "maintenance",
           "Reconcile design and code (Maintenance)."),
    "F6": ("Imports only point to lower layers (models <- repositories <- services <- controllers)",
           "import statements of {code}", "code", "Move the import or the logic to the correct layer."),
    "F7": ("Package imports exist; third-party imports are declared in requirements.txt",
           "import statements and requirements.txt of {code}", "code",
           "Declare the dependency in requirements.txt or fix the import."),
    "F8": ("The recorded entry point module exists", "code manifest and files of {code}", "code",
           "Regenerate the entry point or record the correct one."),
    "F9": ("A container built from the current code starts and answers", "the last deployment check", "deploy",
           "Open Deployment: inspect the failed check, repair, and validate again."),
    "F10": ("Every file change went through Wingman (or was reconciled)", "recorded hashes vs files on disk", "maintenance",
            "Reconcile the hand edits in Maintenance."),
}
