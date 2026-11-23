"""Real-model validation of agent tool selection (Architect, Developer, Tester), bounded and on a copy.

    cd backend
    python ../scripts/validate_agent_tools.py --mock                 # free dry run of the harness
    python ../scripts/validate_agent_tools.py --max-calls 15 --max-usd 0.15 --out ../docs/validation/agent-tools.json

What it does, per experiment:
  1. the agent receives a goal and ONLY its permitted read-only tools (tools/registry.py, PERMISSIONS);
  2. `Agent.investigate` lets the model choose the next tool or "done" (nothing in this script picks a tool);
  3. every call is validated and executed by the registry and recorded as an Activity event (`selected_by: model`);
  4. one final call asks the agent for its conclusion from the observations (no tools, no writes).

Safety: the source project is copied to a temporary workspace (llm-cache excluded, cost meter reset). A hard budget
on the copy (calls and USD, checked before every request, repair attempts included) stops the run before it can
exceed the limit; the chain is the configured one (OpenRouter DeepSeek), no fallback. The evidence file contains no
key: provider errors never include it, and only events are written.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from wingman.agents import Architect  # noqa: E402
from wingman.agents.developer import Developer  # noqa: E402
from wingman.agents.tester import Tester  # noqa: E402
from wingman.config import load_settings  # noqa: E402
from wingman.llm import LLMRouter  # noqa: E402
from wingman.models.code import TestReport  # noqa: E402
from wingman.orchestrator import Orchestrator  # noqa: E402
from wingman.store import EventBus, ProjectStore  # noqa: E402
from wingman.tools.plantuml import PlantUMLRenderer  # noqa: E402
from wingman.tools.registry import PERMISSIONS  # noqa: E402

CONCLUSION = """You are a Wingman agent. Answer the goal using ONLY the observations below (they are results of tools you
chose). Be concrete: name the files, classes, requirement ids and findings you saw. Say what the evidence shows and what it
does not show (structure is not behaviour; a test that could not run proves nothing about the requirement). If the
observations are not enough, say which evidence is missing. At most 180 words."""

EXPERIMENTS = [
    ("architect", Architect, 3,
     "Investigate whether this design is structurally consistent, and identify the classes and requirements involved in "
     "the borrowing workflow (borrowing a copy by barcode)."),
    ("engineer", Developer, 3,
     "Inspect the implementation of the borrowing validation (the rules checked when a member borrows a copy) and "
     "determine whether it matches the approved design. This is an investigation only: do not propose code."),
    ("tester", Tester, 3,
     "Investigate the unsuccessful test run: identify the likely shared root causes, tell environment failures apart from "
     "behavioural assertion failures, and say which evidence should be inspected before proposing a repair."),
]


def prepare(source: Path, workspace: Path, max_calls: int, max_usd: float, report: Path | None) -> str:
    target = workspace / "validation-library"
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("llm-cache"))
    meta_path = target / "wingman.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta.update(id="validation-library", name="Library (validation copy)", job=None, last_failure=None,
                budget={"max_calls_per_project": max_calls, "max_usd_per_project": max_usd, "max_calls_per_operation": 6})
    meta["cost"] = {"usd": 0.0, "input_tokens": 0, "output_tokens": 0, "calls": 0, "cached": 0, "uncertain": False}
    meta_path.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    if report is not None:  # the recorded run (the jinja2 failures) as this copy's latest test run
        data = json.loads(report.read_text(encoding="utf-8"))
        data["code_version"] = meta["versions"].get("code", 0)
        (target / "tests" / "report.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    return "validation-library"


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=str(ROOT / "workspace" / "library"))
    parser.add_argument("--report", default=str(ROOT / "backend" / "tests" / "fixtures" / "library_testrun" / "report.json"))
    parser.add_argument("--mock", action="store_true")
    parser.add_argument("--only", choices=["architect", "engineer", "tester"])
    parser.add_argument("--max-calls", type=int, default=15)
    parser.add_argument("--max-usd", type=float, default=0.15)
    parser.add_argument("--steps", type=int, default=0, help="override the tool steps per agent (0 = default)")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    settings = load_settings()
    settings.force_mock = args.mock
    workspace = Path(tempfile.mkdtemp(prefix="wingman-agent-validation-"))
    settings.workspace = workspace
    project_id = prepare(Path(args.source), workspace, args.max_calls, args.max_usd, Path(args.report))
    router = LLMRouter(settings)
    orch = Orchestrator(settings, ProjectStore(workspace), EventBus(), router,
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))
    project = orch.store.get(project_id)
    await orch._preflight(project)  # deterministic (Docker probe), so the Tester's preflight tool has data

    results = []
    for name, cls, steps, goal in EXPERIMENTS:
        if args.only and args.only != name:
            continue
        started = time.time()
        agent = cls(orch._context(project))
        steps = args.steps or steps
        toolbox = orch._toolbox(project, name, steps)
        error = ""
        observations = conclusion = ""
        try:
            observations = await agent.investigate(goal, toolbox)
            conclusion = await agent.ask(f"{name}.validation", CONCLUSION,
                                         f"### Goal\n{goal}\n\n### Observations from your tools\n{observations or '(none)'}",
                                         None, max_tokens=4000)
        except Exception as e:  # budget stop, provider error: recorded, never retried here
            error = f"{e.__class__.__name__}: {e}"
        events = [e for e in project.events(limit=2000) if e.get("ts", 0) >= started]
        llm = [e for e in events if e["type"] == "llm"]
        results.append({
            "agent": name, "goal": goal, "permitted_tools": list(PERMISSIONS[name]), "max_steps": steps,
            "tool_calls": [{k: e.get(k) for k in ("tool", "args", "status", "selected_by", "chars")} for e in events
                           if e["type"] == "tool" and "selected_by" in e],
            "observations": observations, "conclusion": conclusion, "error": error,
            "llm": [{k: e.get(k) for k in ("task", "model", "status", "attempt", "input_tokens", "output_tokens",
                                           "cost_usd", "cost_known", "seconds", "error")} for e in llm],
        })
        print(f"== {name}: {len(results[-1]['tool_calls'])} tool call(s), {len(llm)} LLM event(s), error={error or '-'}")
        for c in results[-1]["tool_calls"]:
            print(f"   {c['status']:8} {c['tool']} {json.dumps(c['args'])}")

    meta = project.meta()
    summary = {"mode": "mock" if args.mock else "real", "model": settings.agent_config("tester").chain,
               "calls": meta.cost.calls, "cached": meta.cost.cached, "usd": round(meta.cost.usd, 6),
               "input_tokens": meta.cost.input_tokens, "output_tokens": meta.cost.output_tokens,
               "limits": {"max_calls": args.max_calls, "max_usd": args.max_usd}, "experiments": results}
    print(json.dumps({k: v for k, v in summary.items() if k != "experiments"}, indent=1))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    shutil.rmtree(workspace, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
