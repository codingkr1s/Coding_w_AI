"""Run one showcase through Wingman's real orchestrator and record what actually happened.

    cd backend
    python ../scripts/run_showcase.py ../showcases/01-task-manager.json            # real LLM (needs a key in .env)
    python ../scripts/run_showcase.py ../showcases/01-task-manager.json --mock     # canned answers, for CI only
    python ../scripts/run_showcase.py ../showcases/01-task-manager.json --max-usd 2 --max-calls 120   # budget guard

Wingman 2.0 flow: P1-P6 as before; then a deliberate defect is reported as a BUG through the Change Studio
(reproduce -> diagnose -> diff -> approve -> verify), bounded mutation testing measures test strength, and the
maintenance change runs as a ChangePlan (impact -> approve -> targeted code diff -> approve -> verify).

--mock output is labelled "mock" in the result file: the mock provider always answers with the canned TaskFlow project
whatever the idea says, so a mock run proves the pipeline mechanics, never LLM quality. Real runs spend API credits;
start them yourself. Test execution uses Docker when available; with --allow-unsandboxed the tests run directly on
this machine and the result says so.

The result is written to showcases/results/<id>-<mode>.json and .md. Nothing is estimated: unknown values are null.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from wingman.config import load_settings  # noqa: E402
from wingman.llm import LLMRouter  # noqa: E402
from wingman.models.code import CodeManifest, DeployReport, DriftReport, TestReport  # noqa: E402
from wingman.models.verification import MutationReport  # noqa: E402
from wingman.orchestrator import Orchestrator  # noqa: E402
from wingman.store import EventBus, ProjectStore  # noqa: E402
from wingman.tools.plantuml import PlantUMLRenderer  # noqa: E402


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("scenario")
    parser.add_argument("--mock", action="store_true", help="canned answers (CI); result is labelled mock")
    parser.add_argument("--allow-unsandboxed", action="store_true", help="run tests on this machine if Docker is missing")
    parser.add_argument("--workspace", help="where to create the project (default: a temporary folder)")
    parser.add_argument("--max-usd", type=float, default=3.0, help="per-project spend limit for a real run (default 3 USD)")
    parser.add_argument("--max-calls", type=int, default=150, help="per-project AI call limit for a real run")
    parser.add_argument("--mutants", type=int, default=8, help="mutants for the bounded mutation test (0 = skip)")
    args = parser.parse_args()

    scenario = json.loads(Path(args.scenario).read_text(encoding="utf-8"))
    settings = load_settings()
    settings.force_mock = args.mock or settings.force_mock
    settings.allow_unsandboxed = args.allow_unsandboxed or settings.allow_unsandboxed
    workspace = Path(args.workspace) if args.workspace else Path(tempfile.mkdtemp(prefix="wingman-showcase-"))
    settings.workspace = workspace
    router = LLMRouter(settings)
    if not settings.force_mock:
        status = await router.provider_status()
        agents = router.agent_models()
        usable = [spec for spec in agents.get("architect", []) if status.get(spec.split(":")[0], {}).get("ok")]
        if not usable:
            print("No LLM provider is configured for a real run (see .env.example). Use --mock for a canned run.")
            return 2
    mode = "mock" if settings.force_mock else "real"
    renderer = PlantUMLRenderer(settings.plantuml_url, settings.plantuml_public_fallback and not settings.force_mock)
    orch = Orchestrator(settings, ProjectStore(workspace), EventBus(), router, renderer)

    steps: list[dict] = []
    started = time.monotonic()
    project = orch.store.create(scenario["name"], scenario["idea"])
    if mode == "real":  # the budget guard stops the run safely instead of overspending
        meta = project.meta()
        meta.budget = {"max_usd_per_project": args.max_usd, "max_calls_per_project": args.max_calls}
        project.save_meta(meta)

    async def run(name: str, action) -> None:
        t0 = time.monotonic()
        before = project.meta().cost.usd
        wall = time.time()
        error = None
        try:
            action()
            await orch.join(project.id)
        except Exception as e:  # recorded, not hidden
            error = f"{type(e).__name__}: {e}"
        errors = [m["text"] for m in project.chat() if m["kind"] == "error" and m["ts"] >= wall]
        steps.append({"step": name, "seconds": round(time.monotonic() - t0, 1), "error": error or (errors[-1] if errors else None),
                      "phases": {k: v.status for k, v in project.meta().phases.items()},
                      "cost_usd_delta": round(project.meta().cost.usd - before, 5)})

    await run("P1 clarify", lambda: orch.start_project(project.id))
    rounds = 0
    while orch.pending_questions(project) and rounds < 3:
        rounds += 1
        await run(f"P1 answer round {rounds} (defaults)", lambda: orch.submit_answers(project.id, []))
    await run("P1 approve requirements", lambda: orch.approve(project.id, "requirements"))
    message = scenario.get("design_change_mock") if mode == "mock" else scenario["design_change"]  # canned design cannot absorb a real change
    await run("P3 design change (chat)", lambda: orch.developer_message(project.id, message))
    await run("P2/P3 approve design", lambda: orch.approve(project.id, "design"))
    if project.meta().phases["design"].status != "approved":  # blocked by review errors: recorded, never hidden
        await run("P2/P3 approve design with override (review errors)",
                  lambda: orch.approve(project.id, "design", "automated showcase run: review errors accepted and recorded"))
    await run("P4 generate code", lambda: orch.generate_code(project.id))
    await run("P4 approve code", lambda: orch.approve(project.id, "code"))
    if project.meta().phases["code"].status != "approved":
        await run("P4 approve code with override (deviations)",
                  lambda: orch.approve(project.id, "code", "automated showcase run: deviations accepted and recorded"))
    await run("P5 generate tests", lambda: orch.generate_tests(project.id))
    await run("P5 run tests", lambda: orch.run_tests(project.id))
    green = project.read("testrun", TestReport)

    await run("P5 approve tests", lambda: orch.approve(project.id, "tests"))
    await run("P6 generate deployment files", lambda: orch.generate_deploy(project.id))
    await run("P6 build and start container", lambda: orch.validate_deploy(project.id))
    await run("P6 approve deployment", lambda: orch.approve(project.id, "deploy"))

    # Bug report through the Change Studio: a deliberate defect the tests must catch.
    mutation, bug = None, None
    if green and green.ok:
        mutation = _mutate(project)
        if mutation:
            bug = await change(orch, project, run, "bug", scenario.get("bug_report") or
                               "Invalid input is accepted although the requirements say it must be rejected.")

    mutation_testing = None
    report_now = project.read("testrun", TestReport)
    if args.mutants and report_now and report_now.ok:
        await run("P5 bounded mutation testing", lambda: orch.run_mutation(project.id, args.mutants))
        mt = project.read("mutation", MutationReport)
        mutation_testing = ({"sampled": len(mt.mutants), "killed": mt.killed, "survived": mt.survived, "score": mt.score,
                             "runner": mt.runner, "sites": mt.candidates} if mt else None)

    # Maintenance change as a ChangePlan (impact -> approve -> code diff -> approve -> verify).
    maintenance = await change(orch, project, run, "requirement", scenario["maintenance_change"])
    await run("P7 scan drift", lambda: orch.scan_drift(project.id))
    verification = orch.verification_of(project)

    result = _summarise(orch, project, scenario, mode, steps, mutation, time.monotonic() - started)
    result |= {"bug_change": bug, "change": maintenance, "mutation_testing": mutation_testing,
               "verification": {"summary": verification["summary"], "risks": verification["risks"],
                                "fitness": {c["id"]: c["status"] for c in verification["fitness"]}},
               "model_config": router.agent_models(), "budget": orch.budget_limits(project).as_dict(),
               "llm_cached": project.meta().cost.cached, "cost_uncertain": project.meta().cost.uncertain,
               "date": time.strftime("%Y-%m-%d %H:%M")}
    out = ROOT / "showcases" / "results"
    out.mkdir(exist_ok=True)
    (out / f"{scenario['id']}-{mode}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (out / f"{scenario['id']}-{mode}.md").write_text(_markdown(result), encoding="utf-8")
    print(_markdown(result))
    print(f"Project files: {project.dir}")
    return 0


async def change(orch, project, run, kind: str, text: str) -> dict:
    """Run one ChangePlan through analysis, approval(s) and verification; return what happened."""
    plan = None

    def create():
        nonlocal plan
        plan = orch.create_change(project.id, kind, text)

    await run(f"P7 {kind} change: analyse", create)
    if plan is None:
        return {"status": "not created"}
    current = orch.get_change(project, plan.id)
    if current.status == "awaiting_approval":
        resolution = "close" if kind == "bug" else None
        await run(f"P7 {kind} change: approve plan", lambda: orch.approve_change(project.id, plan.id, resolution))
        current = orch.get_change(project, plan.id)
    if current.status == "awaiting_code_approval":
        await run(f"P7 {kind} change: approve code diff", lambda: orch.approve_change_code(project.id, plan.id))
        current = orch.get_change(project, plan.id)
    if current.status == "verification_failed" and current.repair_rounds < 2:
        await run(f"P7 {kind} change: repair", lambda: orch.repair_change(project.id, plan.id))
        current = orch.get_change(project, plan.id)
        if current.status == "awaiting_code_approval":
            await run(f"P7 {kind} change: approve repair", lambda: orch.approve_change_code(project.id, plan.id))
            current = orch.get_change(project, plan.id)
    v = current.verification
    return {"id": current.id, "kind": kind, "status": current.status, "request": text,
            "requirements_diff": current.requirements_diff, "design_diff": current.design_diff,
            "files_changed": [c.path for c in current.code_changes], "llm_calls": current.llm_calls,
            "cached": current.llm_cached, "error": current.error,
            "verification": v.model_dump() if v else None,
            "impact": {"confirmed": sum(i.relation == "confirmed" for i in current.impact),
                       "direct": sum(i.relation == "direct" for i in current.impact),
                       "inferred": sum(i.relation == "inferred" for i in current.impact)}}


def _mutate(project) -> dict | None:
    """Deliberate defect: the first `raise` in a *services.py becomes `pass`. Returns what changed (or None)."""
    app = project.dir / "app"
    for path in sorted(app.rglob("services.py")):
        text = path.read_text(encoding="utf-8")
        match = re.search(r"^(\s+)raise \w+(?:Error|Exception)\(.*\)\s*$", text, re.M)
        if match:
            path.write_text(text[:match.start()] + match.group(1) + "pass" + text[match.end():], encoding="utf-8")
            return {"file": path.relative_to(app).as_posix(), "replaced": match.group(0).strip(), "with": "pass"}
    return None


def _summarise(orch, project, scenario, mode, steps, mutation, seconds) -> dict:
    meta = project.meta()
    tests = project.read("testrun", TestReport)
    code = project.read("code", CodeManifest)
    deploy = project.read("deploy", DeployReport)
    drift = project.read("drift", DriftReport)
    from wingman.models.requirements import RequirementsDoc
    reqs = project.read("requirements", RequirementsDoc)
    matrix = orch.trace_of(project)["matrix"]
    return {
        "scenario": scenario["id"], "level": scenario["level"], "mode": mode,
        "note": ("MOCK RUN: canned answers (TaskFlow) regardless of the idea; proves pipeline mechanics only."
                 if mode == "mock" else "Real LLM run."),
        "total_seconds": round(seconds, 1),
        "llm": {"calls": meta.cost.calls, "input_tokens": meta.cost.input_tokens, "output_tokens": meta.cost.output_tokens,
                "cost_usd": round(meta.cost.usd, 4) if mode == "real" else None},
        "final_phases": {k: v.status for k, v in meta.phases.items()},
        "requirements": len(reqs.requirements) if reqs else 0,
        "code": {"files": len(code.files) if code else 0, "deviations": len(code.deviations) if code else 0,
                 "blocking_deviations": sum(d.severity == "error" for d in code.deviations) if code else 0},
        "tests": ({"runner": tests.runner, "ok": tests.ok, "counts": tests.counts, "uncovered_requirements": tests.uncovered,
                   "attempt": tests.attempt} if tests else None),
        "mutation": mutation,
        "deployment": ({"files": deploy.files, "verified_by_real_container_run": deploy.verified,
                        "checks": {c.name: c.status for c in deploy.checks}} if deploy else None),
        "drift_after_maintenance": ({"structural_items": len([i for i in drift.items if i.severity != "info" and i.kind != "file_edited"]),
                                     "edited_files": drift.edited_files} if drift else None),
        "traceability": {"requirements": len(matrix), "with_code": sum(bool(r["code"]) for r in matrix),
                         "with_tests": sum(bool(r["tests"]) for r in matrix)} if matrix else None,
        "steps": steps,
        "manual_interventions": "none by this script (answers: defaults)",
    }


def _markdown(r: dict) -> str:
    lines = [f"# Showcase {r['scenario']} ({r['level']}), mode: {r['mode']}", "", f"> {r['note']}", "",
             f"- Total time: {r['total_seconds']} s; LLM calls: {r['llm']['calls']}; tokens in/out: "
             f"{r['llm']['input_tokens']}/{r['llm']['output_tokens']}; cost: {r['llm']['cost_usd']}",
             f"- Requirements: {r['requirements']}; code files: {r['code']['files']}; deviations: {r['code']['deviations']} "
             f"({r['code']['blocking_deviations']} blocking)",
             f"- Tests: {json.dumps(r['tests'])}", f"- Mutation: {json.dumps(r['mutation'])}",
             f"- Deployment: {json.dumps(r['deployment'])}", f"- Drift after maintenance: {json.dumps(r['drift_after_maintenance'])}",
             f"- Traceability: {json.dumps(r['traceability'])}", f"- Final phases: {json.dumps(r['final_phases'])}",
             f"- Bug report (Change Studio): {json.dumps(_brief(r.get('bug_change')))}",
             f"- Maintenance change (Change Studio): {json.dumps(_brief(r.get('change')))}",
             f"- Mutation testing: {json.dumps(r.get('mutation_testing'))}",
             f"- Verification summary: {json.dumps((r.get('verification') or {}).get('summary'))}",
             f"- Cached AI answers: {r.get('llm_cached')}; budget: {json.dumps(r.get('budget'))}", "",
             "| Step | s | cost delta | error |", "|---|---|---|---|"]
    for s in r["steps"]:
        lines.append(f"| {s['step']} | {s['seconds']} | {s['cost_usd_delta']} | {(s['error'] or '')[:90]} |")
    return "\n".join(lines) + "\n"


def _brief(c: dict | None) -> dict | None:
    if not c:
        return None
    v = c.get("verification") or {}
    return {"id": c.get("id"), "status": c.get("status"), "files": c.get("files_changed"), "llm_calls": c.get("llm_calls"),
            "tests": f"{v.get('passed')} passed / {(v.get('failed') or 0) + (v.get('errors') or 0)} failing" if v else None,
            "structural_differences": v.get("structural_differences") if v else None}


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
