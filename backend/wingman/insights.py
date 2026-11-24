"""Read models for the Living Blueprint, version comparison and the Evidence Lab (mixed into the Orchestrator).

All of it is derived from persisted artefacts; nothing is estimated. A status is only "verified" when a test run on
the current code version passed; "approved" only when the artefact version is the approved one.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

from .config import REPO_ROOT
from .models.code import CodeManifest, DeployReport, DriftReport, TestReport
from .models.design import DesignModel
from .models.requirements import RequirementsDoc
from .models.verification import MutationReport
from .outcomes import deploy_outcome
from .store import Project
from .tools.codewriter import CodeWriter
from .tools.docs import design_diff, requirements_diff
from .tools.failures import could_not_run
from .tools.preflight import local_roots

LAYER = {"requirement": 0, "use-case": 1, "decision": 1, "actor": 1, "class": 2, "sequence": 2, "component": 2,
         "code": 3, "file": 3, "test": 4}


class InsightsMixin:
    # ------------------------------------------------------------------ Living Blueprint

    def blueprint_of(self, project: Project) -> dict[str, Any]:
        meta = project.meta()
        trace = self.trace_of(project)
        verification = self.verification_of(project)
        req_status = {r["id"]: r["status"] for r in verification["requirements"]}
        reqs = project.read("requirements", RequirementsDoc)
        design = project.read("design", DesignModel)
        manifest = project.read("code", CodeManifest)
        drift = project.read("drift", DriftReport)
        report = project.read("testrun", TestReport)
        deploy = project.read("deploy", DeployReport)
        code_version = meta.versions.get("code", 0)
        test_currency = self._currency(project, report)

        modified_reqs: set[str] = set()
        approved_r = meta.approved_versions.get("requirements")
        if reqs and approved_r and approved_r != meta.versions.get("requirements"):
            old = project.version("requirements", approved_r, RequirementsDoc)
            diff = requirements_diff(old, reqs)
            modified_reqs = set(diff["added"]) | set(diff["changed"])
        modified_design: set[str] = set()
        approved_d = meta.approved_versions.get("design")
        if design and approved_d and approved_d != meta.versions.get("design"):
            old_d = project.version("design", approved_d, DesignModel)
            d = design_diff(old_d, design)
            modified_design = set(d["added"]) | set(d["changed"])
        drift_by: dict[str, list[tuple[str, str]]] = {}   # trace node id -> [(drift kind, detail)]
        for item in drift.items if drift else []:
            if item.kind == "file_edited" or item.severity == "info":
                continue                                   # hand edits are shown as "modified"; info = accepted extras
            if item.kind == "syntax_error":
                key = f"file:{item.path or item.element}"
            elif item.element.startswith("class:"):
                key = item.element
            else:
                key = "class:" + item.element.split(".")[0]
            drift_by.setdefault(key, []).append((item.kind, item.detail))
            if item.path and key != f"file:{item.path}":
                drift_by.setdefault(f"file:{item.path}", []).append((item.kind, item.detail))
        edited = set(drift.edited_files) if drift else set()
        test_outcome, test_case = {}, {}
        rank = {"error": 3, "failed": 3, "skipped": 1, "passed": 0}
        if report is not None:
            for c in report.cases:
                # Parametrised tests report one result per parameter ("test_x[None]"); the trace has one node
                # "test_x": it passes only if every variant passes, and fails with the first failing variant.
                key = f"test:{c.id.split('[', 1)[0]}"
                if key not in test_outcome or rank[c.outcome] > rank[test_outcome[key]]:
                    test_outcome[key] = c.outcome
                    test_case[key] = c
        local = local_roots(CodeWriter(project).list_files())
        design_phase = meta.phases["design"].status
        code_phase = meta.phases["code"].status

        nodes = []
        for n in trace["nodes"]:
            kind = n["type"]
            ident = n["id"]
            reasons: list[str] = []
            if kind == "requirement":
                status = req_status.get(ident, "unverified")
                if ident in modified_reqs:
                    status, reasons = "modified", ["changed since the approved version"]
                elif meta.phases["requirements"].status != "approved":
                    reasons.append("requirements not approved yet")
                row = next((r for r in trace["matrix"] if r["id"] == ident), None)
                if row and row.get("status") == "missing" and row.get("type") == "functional":
                    status, reasons = "missing", ["no use case or class realises it"]
            elif kind in ("use-case", "class", "sequence", "component", "decision", "actor"):
                status = {"approved": "approved", "stale": "stale"}.get(design_phase, "draft")
                if ident in modified_design:
                    status, reasons = "modified", ["changed since the approved design"]
                if ident in drift_by:
                    kinds = {k for k, _ in drift_by[ident]}
                    status = "missing" if kinds & {"missing_class", "missing_method"} else "inconsistent"
                    reasons = [d for _, d in drift_by[ident]][:3]
            elif kind == "file":
                path = ident.removeprefix("file:")
                status = "stale" if code_phase == "stale" else "approved" if code_phase == "approved" else "draft"
                if path in edited:
                    status, reasons = "modified", ["edited by hand after generation"]
                if ident in drift_by and path not in edited:
                    status, reasons = "inconsistent", [d for _, d in drift_by[ident]][:3]
                if n["detail"] == "deployment artefact":
                    ok = deploy is not None and deploy.verified and deploy.code_version == code_version
                    status, reasons = ("verified", ["container built, started and answered"]) if ok else \
                        ("unverified", ["container not validated for the current code"])
            elif kind == "code":
                cls = "class:" + ident.removeprefix("code:").split(".")[0]
                status = "inconsistent" if cls in drift_by else ("stale" if code_phase == "stale" else "approved")
                reasons = [d for _, d in drift_by.get(cls, [])][:2]
            elif kind == "test":
                outcome = test_outcome.get(ident)
                current = report is not None and test_currency.valid
                case = test_case.get(ident)
                status = ("unverified" if outcome is None else "stale" if not current else
                          "verified" if outcome == "passed" else
                          ("blocked" if case is not None and could_not_run(case, local) else "failing")
                          if outcome in ("failed", "error") else "unverified")
                reasons = ["no run includes this test"] if outcome is None else (
                    [test_currency.reason] if not current else
                    [test_currency.reason] if test_currency.state == "equivalent" else [])
            else:
                status = "draft"
            nodes.append({**n, "status": status, "reasons": reasons, "layer": LAYER.get(kind, 2)})
        return {"nodes": nodes, "edges": trace["edges"], "matrix": trace["matrix"],
                "versions": {k: meta.versions.get(k, 0) for k in ("requirements", "design", "code", "testrun")},
                "approved": meta.approved_versions,
                "legend": {
                    "verified": "tests linked to it passed on the current code",
                    "failing": "a linked test failed in the latest run",
                    "blocked": "linked tests could not run (environment or test setup); no evidence either way",
                    "approved": "part of an approved version; behaviour not proven by this alone",
                    "modified": "changed since the approved version",
                    "stale": "built from an older upstream version, or evidence from older code",
                    "inconsistent": "design and code differ (AST comparison)",
                    "missing": "required by an upstream artefact but absent",
                    "unverified": "no executed evidence",
                    "draft": "not approved yet"}}

    # ------------------------------------------------------------------ version comparison

    def compare_versions(self, project: Project, artefact: str, a: int, b: int) -> dict[str, Any]:
        if artefact not in ("requirements", "design"):
            raise ValueError("Only requirements and design versions can be compared.")
        model = RequirementsDoc if artefact == "requirements" else DesignModel
        old, new = project.version(artefact, a, model), project.version(artefact, b, model)
        if old is None or new is None:
            raise KeyError(f"{artefact} v{a} or v{b}")
        history = {h["version"]: h for h in project.history() if h["artefact"] == artefact}
        if artefact == "requirements":
            diff = requirements_diff(old, new)
            before = {r.id: r for r in old.requirements}
            after = {r.id: r for r in new.requirements}
            details = {rid: {"before": before[rid].model_dump(), "after": after[rid].model_dump()} for rid in diff["changed"]}
            details |= {rid: {"after": after[rid].model_dump()} for rid in diff["added"]}
            details |= {rid: {"before": before[rid].model_dump()} for rid in diff["removed"]}
            relationships = {"added": [], "removed": []}
        else:
            diff = design_diff(old, new)
            from .tools.docs import _elements
            eo, en = _elements(old), _elements(new)
            details = {ref: {"before": eo[ref].model_dump() if ref in eo else None, "after": en[ref].model_dump() if ref in en else None}
                       for ref in diff["added"] + diff["changed"] + diff["removed"]}
            rel = lambda d: {f"{r.source} -{r.kind}-> {r.target}" for r in d.relationships}  # noqa: E731
            relationships = {"added": sorted(rel(new) - rel(old)), "removed": sorted(rel(old) - rel(new))}
        from .tools.design_changes import design_changes, requirement_changes
        changes = requirement_changes(old, new) if artefact == "requirements" else design_changes(old, new)
        return {"artefact": artefact, "a": a, "b": b, "diff": diff, "details": details, "relationships": relationships,
                "changes": changes, "a_meta": history.get(a), "b_meta": history.get(b)}

    # ------------------------------------------------------------------ Evidence Lab

    def evidence_of(self, project: Project) -> dict[str, Any]:
        meta = project.meta()
        verification = self.verification_of(project)
        llm = [e for e in project.events(limit=100_000) if e.get("type") == "llm"]
        ok = [e for e in llm if e.get("status") == "ok"]
        models = Counter(e.get("model", "?") for e in ok)
        mode = "none" if not ok else "mock" if all(str(m).startswith("mock:") for m in models) else \
            "real" if not any(str(m).startswith("mock:") for m in models) else "mixed"
        by_agent: dict[str, dict[str, float]] = {}
        for e in ok:
            a = by_agent.setdefault(e.get("agent", "?"), {"calls": 0, "input_tokens": 0, "output_tokens": 0, "usd": 0.0})
            a["calls"] += 1
            a["input_tokens"] += e.get("input_tokens", 0)
            a["output_tokens"] += e.get("output_tokens", 0)
            a["usd"] = round(a["usd"] + e.get("cost_usd", 0.0), 5)
        plans = self.list_changes(project)
        mutation = project.read("mutation", MutationReport)
        rows = verification["requirements"]
        functional = [r for r in rows if r["type"] == "functional"]
        criteria = verification["quality"].get("criteria", [])
        deploy_report = project.read("deploy", DeployReport)
        manifest = project.read("code", CodeManifest)
        return {
            "project": {"id": project.id, "name": meta.name, "created_at": meta.created_at,
                        "phases": {k: v.status for k, v in meta.phases.items()}, "versions": meta.versions},
            "llm": {"mode": mode, "calls": meta.cost.calls, "cached": meta.cost.cached,
                    "input_tokens": meta.cost.input_tokens, "output_tokens": meta.cost.output_tokens,
                    "usd": round(meta.cost.usd, 4), "usd_uncertain": meta.cost.uncertain,
                    "failed_calls": sum(e.get("status") == "failed" for e in llm),
                    "models": dict(models), "by_agent": by_agent},
            "scope": "project",
            "requirements": {"total": len(rows), "functional": len(functional), "non_functional": len(rows) - len(functional),
                             "verified": sum(r["status"] == "verified" for r in functional),
                             "verified_all": sum(r["status"] == "verified" for r in rows),
                             "with_tests": sum(bool(r["tests"]) for r in functional),
                             "by_status": dict(Counter(r["status"] for r in rows)),
                             "criteria": len(criteria),
                             "criteria_with_passing_evidence": sum(c["status"] == "passed" for c in criteria),
                             "criteria_by_status": dict(Counter(c["status"] for c in criteria)),
                             "versions": {"requirements": meta.versions.get("requirements", 0),
                                          "code": meta.versions.get("code", 0)}},
            "code": {"files": len(manifest.files) if manifest else None,
                     "source_files": sum(f.kind == "source" for f in manifest.files) if manifest else None,
                     "test_files": sum(f.kind == "test" for f in manifest.files) if manifest else None},
            "tests": verification["tests"],
            "fitness": {"passed": sum(c["status"] == "passed" for c in verification["fitness"]),
                        "failed": sum(c["status"] == "failed" for c in verification["fitness"]),
                        "warnings": sum(c["status"] == "warning" for c in verification["fitness"]),
                        "not_run": sum(c["status"] == "not_run" for c in verification["fitness"]),
                        "total": len(verification["fitness"]), "checks": verification["fitness"],
                        "code_version": meta.versions.get("code", 0)},
            "mutation": ({"score": mutation.score, "killed": mutation.killed, "survived": mutation.survived,
                          "sampled": len(mutation.mutants), "code_version": mutation.code_version,
                          "current": self._currency(project, mutation, "mutation run").valid,
                          "currency": verification["mutation"].get("currency") if verification["mutation"] else None}
                         if mutation else None),
            "deploy": (verification["deploy"] | {"outcome": deploy_outcome(deploy_report)}
                       if verification["deploy"] and deploy_report is not None else verification["deploy"]),
            "structure": verification["structure"],
            "changes": {"total": len(plans), "by_status": dict(Counter(p.status for p in plans)),
                        "by_kind": dict(Counter(p.kind for p in plans)),
                        "llm_calls": sum(p.llm_calls for p in plans), "cached": sum(p.llm_cached for p in plans),
                        "items": [{"id": p.id, "kind": p.kind, "status": p.status, "request": p.request[:160],
                                   "llm_calls": p.llm_calls, "verification": p.verification.model_dump() if p.verification else None}
                                  for p in plans[:20]]},
            "overrides": [c for c in project._read_jsonl("changes.jsonl") if c.get("kind") == "override"],
            # Showcase runs of OTHER projects are global and served separately (/api/showcases): they prove nothing
            # about this project.
        }


def showcase_results() -> list[dict[str, Any]]:
    """Recorded showcase runs from showcases/results (mock and real runs are labelled by the runner)."""
    folder = REPO_ROOT / "showcases" / "results"
    out = []
    for path in sorted(folder.glob("*.json")) if folder.exists() else []:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"file": path.name, "scenario": data.get("scenario"), "level": data.get("level"), "mode": data.get("mode"),
                    "date": data.get("date"), "total_seconds": data.get("total_seconds"), "llm": data.get("llm"),
                    "tests": data.get("tests"), "deployment_verified": (data.get("deployment") or {}).get("verified_by_real_container_run"),
                    "final_phases": data.get("final_phases"), "verification": data.get("verification"),
                    "change": data.get("change"), "note": data.get("note")})
    return out

