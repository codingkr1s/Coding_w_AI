"""Reproduce and repair a real deployment failure on a COPY of a project (no AI call, real Docker).

    cd backend
    python ../scripts/validate_deploy_repair.py --source ../workspace/sports-booking-manager --out ../docs/validation/deploy-repair.json

Steps: copy the project to a temporary workspace -> validate the deployment as recorded (build, smoke, probe) ->
diagnose -> apply the proposed repair (what the "Apply repair" button does) -> validate again. The original project is
never written; the temporary workspace and Wingman's check image/volumes are removed afterwards.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from wingman.config import load_settings  # noqa: E402
from wingman.llm import LLMRouter  # noqa: E402
from wingman.models.code import DeployReport  # noqa: E402
from wingman.orchestrator import Orchestrator  # noqa: E402
from wingman.store import EventBus, ProjectStore  # noqa: E402
from wingman.tools.plantuml import PlantUMLRenderer  # noqa: E402


def snapshot(report: DeployReport) -> dict:
    return {"outcome": report.outcome, "verified": report.verified,
            "checks": [c.model_dump() | {"detail": c.detail[-300:]} for c in report.checks],
            "diagnosis": ({k: v for k, v in report.diagnosis.items() if k != "evidence"} if report.diagnosis else None)}


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    settings = load_settings()
    settings.force_mock = True                 # no model call can happen
    workspace = Path(tempfile.mkdtemp(prefix="wingman-deploy-validation-"))
    settings.workspace = workspace
    source = Path(args.source)
    shutil.copytree(source, workspace / source.name, ignore=shutil.ignore_patterns("llm-cache"))
    orch = Orchestrator(settings, ProjectStore(workspace), EventBus(), LLMRouter(settings),
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))
    project = orch.store.get(source.name)
    meta = project.meta()
    meta.job = None
    project.save_meta(meta)
    result: dict = {"project": source.name, "mode": "copy, no AI call, real Docker"}
    try:
        await orch._validate_deploy(project)
        before = project.read("deploy", DeployReport)
        result["before"] = snapshot(before)
        print("before:", before.outcome, "|", (before.diagnosis or {}).get("title"))
        repair = (before.diagnosis or {}).get("repair")
        if repair:
            result["repair"] = {"id": repair["id"], "title": repair["title"], "diff": repair["diffs"]}
            await orch._apply_deploy_repair(project, repair["id"])
            after = project.read("deploy", DeployReport)
            result["after"] = snapshot(after)
            print("after:", after.outcome, "verified:", after.verified)
            for c in after.checks:
                print(f"   {c.status:8} {c.name}: {c.detail[:120]}")
        result["llm_calls"] = project.meta().cost.calls - meta.cost.calls
    finally:
        shutil.rmtree(workspace, ignore_errors=True)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0 if result.get("after", {}).get("verified") else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
