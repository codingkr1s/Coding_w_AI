"""Re-run the deterministic verification of a recorded showcase project. No AI call is possible: the LLM is forced to mock.

    cd backend
    python ../scripts/reevaluate_showcase.py ../showcases/runs/01-task-manager-real --mutants 6 --mutants 12

Runs the existing tests in the sandbox, analyses test quality, runs bounded mutation testing (once per --mutants
value; the last run is the one stored), revalidates the deployment against the current code, scans for drift, and
writes `reevaluation.json` next to the project with before/after evidence. Nothing is regenerated.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from wingman.config import load_settings  # noqa: E402
from wingman.llm import LLMRouter  # noqa: E402
from wingman.models.code import DeployReport, DriftReport, TestReport  # noqa: E402
from wingman.models.verification import MutationReport  # noqa: E402
from wingman.orchestrator import Orchestrator  # noqa: E402
from wingman.store import EventBus, ProjectStore  # noqa: E402
from wingman.tools.plantuml import PlantUMLRenderer  # noqa: E402


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("project", help="path to a recorded project folder")
    parser.add_argument("--mutants", type=int, action="append", default=[])
    args = parser.parse_args()
    folder = Path(args.project).resolve()
    settings = load_settings()
    settings.force_mock = True            # guarantees that no model is called
    settings.workspace = folder.parent
    orch = Orchestrator(settings, ProjectStore(folder.parent), EventBus(), LLMRouter(settings),
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))
    project = orch.store.get(folder.name)
    before = {"mutation": _mutation(project.read("mutation", MutationReport)),
              "deploy": _deploy(project.read("deploy", DeployReport)), "code_version": project.meta().versions.get("code")}
    out: dict = {"date": time.strftime("%Y-%m-%d %H:%M"), "llm_calls": 0, "before": before, "steps": []}

    async def step(name, start):
        t0 = time.monotonic()
        start()
        await orch.join(project.id)
        out["steps"].append({"step": name, "seconds": round(time.monotonic() - t0, 1)})

    await step("run tests", lambda: orch.run_tests(project.id))
    report = project.read("testrun", TestReport)
    out["tests"] = {"runner": report.runner, "ok": report.ok, "counts": report.counts, "code_version": report.code_version}
    quality = orch.test_quality_of(project)
    out["quality"] = {"summary": quality.summary, "entry": quality.entry.model_dump() if quality.entry else None,
                      "gaps": [g.model_dump() for g in quality.gaps],
                      "criteria": {"total": len(quality.criteria), "passed": sum(c.status == "passed" for c in quality.criteria),
                                   "by_marker": quality.by_marker, "inferred": quality.inferred,
                                   "no_test": [f"{c.requirement_id}#{c.index}" for c in quality.criteria if c.status == "no_test"]}}
    out["mutation_runs"] = []
    for n in args.mutants or [6]:
        await step(f"mutation testing ({n})", lambda n=n: orch.run_mutation(project.id, n))
        out["mutation_runs"].append(_mutation(project.read("mutation", MutationReport)))
    await step("validate deployment", lambda: orch.validate_deploy(project.id))
    await step("scan drift", lambda: orch.scan_drift(project.id))
    drift = project.read("drift", DriftReport)
    out["after"] = {"deploy": _deploy(project.read("deploy", DeployReport)), "code_version": project.meta().versions.get("code"),
                    "drift": len([i for i in drift.items if i.severity != "info" and i.kind != "file_edited"]) if drift else None}
    out["llm_calls"] = project.meta().cost.calls - 0  # cumulative project counter; must not grow in this script
    (folder / "reevaluation.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


def _mutation(m: MutationReport | None) -> dict | None:
    if m is None:
        return None
    return {"sampled": len(m.mutants), "killed": m.killed, "survived": m.survived, "equivalent": m.equivalent,
            "invalid": sum(x.outcome == "invalid" for x in m.mutants), "score": m.score, "code_version": m.code_version,
            "runner": m.runner, "sites": m.candidates,
            "mutants": [{"id": x.id, "outcome": x.outcome, "where": f"{x.file}:{x.line}", "function": x.function,
                         "operator": x.operator, "change": f"{x.original} -> {x.mutated}", "affects": x.affects,
                         "hint": x.hint, "caught_by": x.killed_by[:2]} for x in m.mutants]}


def _deploy(d: DeployReport | None) -> dict | None:
    return None if d is None else {"verified": d.verified, "code_version": d.code_version,
                                   "checks": {c.name: c.status for c in d.checks}}


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
