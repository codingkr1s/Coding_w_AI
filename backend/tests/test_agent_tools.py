"""Agent-selected tools: registry, permissions, argument validation, limits, and the Tester choosing tools.

Real: the router, the registry, every tool handler (reusing the existing services), event recording, the diagnosis
flow. Scripted: the model's answers (a fake provider replays tool choices). This proves the plumbing and the
safeguards, not how well a real model chooses: that needs a run with DeepSeek (see ENGINEERING_INTELLIGENCE_VALIDATION).
"""

from __future__ import annotations

import json

import pytest

from wingman.llm import LLMRouter
from wingman.llm.base import LLMResponse, Usage
from wingman.llm.mock_provider import MockProvider
from wingman.orchestrator import Orchestrator
from wingman.store import EventBus, ProjectStore
from wingman.tools.plantuml import PlantUMLRenderer
from wingman.tools.registry import PERMISSIONS, TOOLS, Toolbox, ToolContext, choice_model, describe

from test_lifecycle import app_file, project_with_tests
from test_workflow import run


class Scripted(MockProvider):
    """Answers `<agent>.tools` requests from a script; everything else like the normal mock."""

    def __init__(self, script: list[dict]):
        super().__init__(delay=0)
        self.script = list(script)
        self.seen: list[str] = []

    async def complete(self, model, request):
        if request.task.endswith(".tools"):
            self.seen.append(request.messages[-1]["content"])
            self.max_tokens = request.max_tokens
            answer = self.script.pop(0) if self.script else {"tool": "done", "args_json": "{}"}
            return LLMResponse(text=json.dumps(answer), stop_reason="end_turn", usage=Usage(), model="scripted")
        return await super().complete(model, request)


def orchestrator(settings, provider) -> Orchestrator:
    settings.allow_unsandboxed = True
    return Orchestrator(settings, ProjectStore(settings.workspace), EventBus(), LLMRouter(settings, providers={"mock": provider}),
                        PlantUMLRenderer(settings.plantuml_url, public_fallback=False))


# --- registry ---------------------------------------------------------------------------------------------------

def test_no_agent_can_reach_a_write_shell_or_network_tool():
    assert set(TOOLS) == {"read_file", "list_files", "symbols", "test_failures", "failure_group", "requirement",
                          "design_element", "validate_design", "trace_impact", "drift", "preflight"}
    for agent, names in PERMISSIONS.items():
        assert set(names) <= set(TOOLS), agent


def test_the_selection_schema_only_offers_the_agents_own_tools():
    tester = choice_model("tester").model_json_schema()["properties"]["tool"]["enum"]
    architect = choice_model("architect").model_json_schema()["properties"]["tool"]["enum"]
    assert "read_file" in tester and "trace_impact" not in tester
    assert architect == ["done", "validate_design", "design_element", "requirement", "trace_impact"]
    assert "failure_group(key:" in describe("tester") and "read_file" not in describe("architect")


async def test_calls_are_validated_limited_and_logged(settings, router):
    orch = orchestrator(settings, MockProvider(delay=0))
    project = await project_with_tests(orch)
    events: list[dict] = []
    box = Toolbox("architect", ToolContext(project, lambda: orch.trace_of(project), lambda: orch.test_analysis(project),
                                           lambda: orch._sources(project)), events.append)
    assert "not available to the architect" in box.run("read_file", '{"path": "taskflow/main.py"}')    # permission
    assert "Invalid arguments" in box.run("requirement", '{"id": "REQ-one"}')                          # schema
    assert "Invalid arguments" in box.run("requirement", "not json")
    assert "REQ-1" in box.run("requirement", '{"id": "REQ-1"}')
    box.run("validate_design", "{}")
    assert "limit" in box.run("validate_design", "{}")                                                   # max 1 call
    statuses = [e["status"] for e in events]
    assert statuses[:4] == ["rejected", "rejected", "rejected", "ok"] and "rejected" in statuses[4:]
    assert all(e["selected_by"] == "model" and e["type"] == "tool" for e in events)


# --- scenario 7: the Tester chooses tools while diagnosing ----------------------------------------------------

async def test_the_tester_chooses_tools_and_writes_nothing(settings):
    provider = Scripted([
        {"tool": "test_failures", "args_json": "{}"},
        {"tool": "read_file", "args_json": '{"path": "taskflow/services.py"}'},
        {"tool": "read_file", "args_json": '{"paht": "x"}'},           # a malformed call is refused, not executed
        {"tool": "done", "args_json": "{}"},
    ])
    orch = orchestrator(settings, provider)
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text().replace('raise ValueError("The title must not be empty.")', "pass"))
    await run(orch, project, lambda: orch.run_tests(project.id))
    files_before = {p.name: p.read_text() for p in (project.dir / "app" / "taskflow").glob("*.py")}

    await run(orch, project, lambda: orch.diagnose(project.id))

    tools = [e for e in project.events() if e["type"] == "tool" and e.get("agent") == "tester" and "selected_by" in e]
    assert [(e["tool"], e["status"]) for e in tools] == [("test_failures", "ok"), ("read_file", "ok"), ("read_file", "rejected")]
    assert all(e["selected_by"] == "model" for e in tools)
    # the observations went back to the model: the second request already contains the first tool's result
    assert "failure group" in provider.seen[1] and "def " in provider.seen[2]
    assert {p.name: p.read_text() for p in (project.dir / "app" / "taskflow").glob("*.py")} == files_before   # read-only
    from wingman.models.code import Proposal
    assert project.read("proposal", Proposal) is not None                     # the diagnosis still completed


async def test_the_mock_model_gathers_no_evidence_and_no_tool_call_is_invented(settings):
    orch = orchestrator(settings, MockProvider(delay=0))
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text().replace('raise ValueError("The title must not be empty.")', "pass"))
    await run(orch, project, lambda: orch.run_tests(project.id))
    await run(orch, project, lambda: orch.diagnose(project.id))
    assert not [e for e in project.events() if e["type"] == "tool" and "selected_by" in e]


async def test_tool_steps_are_bounded_even_if_the_model_never_says_done(settings):
    provider = Scripted([{"tool": "list_files", "args_json": "{}"}] * 20)
    orch = orchestrator(settings, provider)
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text().replace('raise ValueError("The title must not be empty.")', "pass"))
    await run(orch, project, lambda: orch.run_tests(project.id))
    await run(orch, project, lambda: orch.diagnose(project.id))
    tools = [e for e in project.events() if e["type"] == "tool" and "selected_by" in e]
    assert len(provider.seen) == 4                                      # max 4 selection steps
    assert [e["status"] for e in tools] == ["ok", "rejected", "rejected", "rejected"]   # list_files: max 1 call


async def test_tool_choice_leaves_room_for_hidden_reasoning_tokens(settings):
    # Regression: with 600 tokens a reasoning model (DeepSeek at effort medium) could be cut off before answering.
    provider = Scripted([{"tool": "done", "args_json": "{}"}])
    orch = orchestrator(settings, provider)
    project = await project_with_tests(orch)
    from wingman.agents import Architect
    await Architect(orch._context(project)).investigate("Check the design.", orch._toolbox(project, "architect", 2))
    assert provider.max_tokens >= 4000


# --- safety and robustness (deterministic; no real model call is spent on invalid inputs) -----------------------

async def tester_box(settings):
    orch = orchestrator(settings, MockProvider(delay=0))
    project = await project_with_tests(orch)
    events: list[dict] = []
    ctx = ToolContext(project, lambda: orch.trace_of(project), lambda: orch.test_analysis(project), lambda: orch._sources(project))
    return orch, project, Toolbox("tester", ctx, events.append), events


async def test_paths_outside_the_application_are_never_read(settings):
    orch, project, box, _ = await tester_box(settings)
    for path in ("../wingman.json", "../../.env", "/etc/passwd", "C:/Windows/win.ini", ".wingman/manifest.json",
                 "taskflow/../../wingman.json"):
        fresh = Toolbox("tester", box.ctx, lambda e: None)                         # one call each, below the limit
        result = fresh.run("read_file", json.dumps({"path": path}))
        assert result.startswith("No such file"), (path, result[:80])
        assert "TaskFlow" not in result and "OPENROUTER" not in result


async def test_missing_unknown_and_excess_calls_are_refused(settings):
    orch, project, box, events = await tester_box(settings)
    assert "Invalid arguments" in box.run("failure_group", "{}")                    # missing required argument
    assert "not available" in box.run("rm_rf", "{}")                                # unknown tool
    assert "not available" in box.run("drift", "{}")                                 # exists, but not the Tester's
    assert "Invalid arguments" in box.run("read_file", '["taskflow/main.py"]')      # not an object
    box.run("test_failures", "{}")
    assert "limit" in box.run("test_failures", "{}")                                 # repeated beyond its limit
    assert [e["status"] for e in events] == ["rejected"] * 4 + ["ok", "rejected"]


async def test_long_files_can_be_read_one_symbol_at_a_time(settings):
    orch, project, box, _ = await tester_box(settings)
    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text() + "\n" + "# padding\n" * 1200)       # longer than one tool result
    whole = box.run("read_file", '{"path": "taskflow/services.py"}')
    assert "more characters cut off" in whole and "symbol" in whole
    part = box.run("read_file", '{"path": "taskflow/services.py", "symbol": "TaskService.complete_task"}')
    assert part.startswith("(lines ") and "def complete_task" in part and "def delete_task" not in part
    assert "No class or function" in box.run("read_file", '{"path": "taskflow/services.py", "symbol": "Nope.x"}')


async def test_failure_summary_explains_phases_and_trace_results_carry_names(settings):
    orch, project, box, _ = await tester_box(settings)
    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text().replace('raise ValueError("The title must not be empty.")', "pass"))
    await run(orch, project, lambda: orch.run_tests(project.id))
    summary = box.run("test_failures", "{}")
    assert "Every test that did not pass belongs to exactly one failure group" in summary and "in the test body" in summary
    architect = Toolbox("architect", box.ctx, lambda e: None)
    impact = architect.run("trace_impact", '{"ref": "class:TaskService"}')
    assert "UC-1 " in impact or "REQ-1 " in impact                                    # ids come with their names


async def test_tool_failures_timeouts_and_missing_artefacts_are_observations(settings, monkeypatch):
    import time as _time
    from wingman.tools import registry
    orch, project, box, events = await tester_box(settings)
    project.dir.joinpath("tests", "report.json").unlink()                           # no test run recorded
    assert box.run("test_failures", "{}") == "No test run recorded."
    def boom(ctx, a):
        raise RuntimeError("disk on fire")
    def slow(ctx, a):
        _time.sleep(0.5)
        return "late"
    monkeypatch.setitem(registry.TOOLS, "preflight", registry.ToolSpec("preflight", "x", registry.NoArgs, boom, 3))
    assert "failed: RuntimeError" in box.run("preflight", "{}")
    monkeypatch.setattr(registry, "TOOL_TIMEOUT_S", 0.1)
    monkeypatch.setitem(registry.TOOLS, "preflight", registry.ToolSpec("preflight", "x", registry.NoArgs, slow, 3))
    assert "did not finish" in box.run("preflight", "{}")
    assert [e["status"] for e in events][-2:] == ["error", "error"]


async def test_a_malformed_tool_choice_ends_the_investigation_not_the_job(settings):
    provider = Scripted([{"tool": "rm_rf", "args_json": "{}"}] * 5)                # never valid for the schema
    orch = orchestrator(settings, provider)
    project = await project_with_tests(orch)
    services = app_file(project, "taskflow/services.py")
    services.write_text(services.read_text().replace('raise ValueError("The title must not be empty.")', "pass"))
    await run(orch, project, lambda: orch.run_tests(project.id))
    await run(orch, project, lambda: orch.diagnose(project.id))
    from wingman.models.code import Proposal
    assert project.read("proposal", Proposal) is not None                            # the diagnosis still finished
    stopped = [e for e in project.events() if e["type"] == "tool" and e.get("tool") == "(selection)"]
    assert stopped and stopped[0]["status"] == "rejected"
    assert project.meta().last_failure is None
