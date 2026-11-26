"""The tools agents may choose while they work: one registry, per-agent permissions, validated arguments, all read-only.

Every tool wraps an existing deterministic service (code writer reads, AST symbols, failure analysis, requirement
states, design rules, trace impact, design/code comparison, dependency preflight). Nothing here writes a file, runs a
shell or opens a network connection: consequential actions stay behind the orchestrator's approval gates.

How a tool is used (`Toolbox.run`):
  1. the agent's model returns {"tool": <name>, "args_json": "<JSON object>"} — the name is restricted by the schema to
     the tools this agent is allowed to use;
  2. the arguments are parsed and validated against the tool's Pydantic model; invalid calls are rejected (logged, the
     agent sees the error as its observation);
  3. limits: steps per investigation, calls per tool, result size;
  4. every call is published as an Activity event with `selected_by` ("model" when the model chose it).

The descriptions and argument schemas are MCP-shaped (name, description, JSON schema), so a read-only subset could be
exposed through an MCP server later with a thin adapter; Wingman does not need one to let its own agents use tools.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel, Field, ValidationError

from ..models.design import DesignModel
from ..models.requirements import RequirementsDoc
from ..models.testing import PreflightReport
from ..store import Project
from .codewriter import CodeWriter
from .pyast import parse_module

MAX_RESULT_CHARS = 6000
TOOL_TIMEOUT_S = 15.0        # a read-only tool that takes longer is reported as timed out (its thread is abandoned)


class NoArgs(BaseModel):
    pass


class PathArg(BaseModel):
    path: str = Field(description="File path relative to the application root, e.g. 'pkg/services.py'.", max_length=300)


class ReadArg(BaseModel):
    path: str = Field(description="File path relative to the application root, e.g. 'pkg/services.py'.", max_length=300)
    symbol: str = Field(default="", max_length=120, description=(
        "Optional: a class, function or 'Class.method' in a Python file; returns only its source (use it for long files)."))


class GroupArg(BaseModel):
    key: str = Field(description="Root-cause key from test_failures, e.g. 'missing-module:jinja2'.", max_length=300)


class RequirementArg(BaseModel):
    id: str = Field(description="Requirement id, e.g. 'REQ-4'.", pattern=r"^REQ-\d+$")


class ElementArg(BaseModel):
    name: str = Field(description="A class, use case (UC-n), sequence (SEQ-n) or component name.", max_length=120)


class RefArg(BaseModel):
    ref: str = Field(description="A trace id: 'REQ-4', 'UC-2', 'class:Loan', 'file:pkg/services.py'.", max_length=200)


@dataclass
class ToolContext:
    """What tools may read. The callables come from the orchestrator, so tools reuse its services instead of copies."""

    project: Project
    trace: Callable[[], dict[str, Any]]
    test_analysis: Callable[[], Any]
    sources: Callable[[], dict[str, str]]


@dataclass
class ToolSpec:
    name: str
    description: str
    args: type[BaseModel]
    handler: Callable[[ToolContext, Any], str]
    max_calls: int = 3


def _clip(text: str, hint: str = "") -> str:
    if len(text) <= MAX_RESULT_CHARS:
        return text
    return text[:MAX_RESULT_CHARS] + f"\n… ({len(text) - MAX_RESULT_CHARS} more characters cut off.{hint})"


# ------------------------------------------------------------------ handlers (each reuses an existing service)

def _read_file(ctx: ToolContext, a: ReadArg) -> str:
    text = CodeWriter(ctx.project).read(a.path)
    if text is None:
        return f"No such file: {a.path}. Use list_files to see the files."
    if not a.symbol:
        return _clip(text, " Call read_file again with 'symbol' (a class, function or Class.method; see symbols) to "
                     "read one part." if a.path.endswith(".py") else "")
    source = _symbol_source(text, a.symbol)
    return source if source is not None else f"No class or function '{a.symbol}' in {a.path}. Use symbols to list them."


def _symbol_source(text: str, symbol: str) -> str | None:
    """The source of one class, function or Class.method (AST, no execution)."""
    import ast
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    scope: list[ast.stmt] = tree.body
    node = None
    for part in symbol.split("."):
        node = next((n for n in scope if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                     and n.name == part), None)
        if node is None:
            return None
        scope = node.body
    lines = text.splitlines()
    start = min([d.lineno for d in getattr(node, "decorator_list", [])] + [node.lineno])
    return f"(lines {start}-{node.end_lineno})\n" + "\n".join(lines[start - 1:node.end_lineno])


def _list_files(ctx: ToolContext, _: NoArgs) -> str:
    return "\n".join(CodeWriter(ctx.project).list_files()) or "(no files)"


def _symbols(ctx: ToolContext, a: PathArg) -> str:
    text = CodeWriter(ctx.project).read(a.path)
    if text is None:
        return f"No such file: {a.path}."
    module = parse_module(a.path, text)
    return module.error or "\n".join(
        f"class {c.name}({', '.join(c.bases)}): " + ", ".join(c.methods) for c in module.classes.values()) or "(no classes)"


def _test_failures(ctx: ToolContext, _: NoArgs) -> str:
    analysis = ctx.test_analysis()
    if analysis is None:
        return "No test run recorded."
    s = analysis.summary
    lines = [analysis.headline,
             f"{s['total']} tests: {s['passed']} passed, {s['affected']} did not pass ({s['errors']} errors in setup or "
             f"collection, {s['failed']} failures in the test body), {s['skipped']} skipped. Every test that did not pass "
             "belongs to exactly one failure group below (a group is not proof of one shared root cause)."]
    for g in analysis.groups:
        phases = ", ".join(f"{n} in {'the test body' if p == 'call' else p}" for p, n in g.phases.items())
        lines.append(f"- {g.key} [{g.category}, {len(g.test_ids)} test(s){': ' + phases if phases else ''}, {g.confidence}]: "
                     f"{g.title}. {g.explanation}" + (f" Files: {', '.join(g.files[:4])}" if g.files else ""))
    return "\n".join(lines)


def _failure_group(ctx: ToolContext, a: GroupArg) -> str:
    analysis = ctx.test_analysis()
    group = next((g for g in (analysis.groups if analysis else []) if g.key == a.key), None)
    if group is None:
        return f"No root cause '{a.key}'. Use test_failures to list them."
    return (f"{group.title}\n{group.explanation}\nEvidence: {'; '.join(group.evidence)}\nTests: "
            + ", ".join(group.test_ids[:12]) + (f" (+{len(group.test_ids) - 12})" if len(group.test_ids) > 12 else "")
            + f"\nRequirements: {', '.join(group.requirement_ids) or '-'}\nRepresentative traceback:\n{group.traceback}")


def _requirement(ctx: ToolContext, a: RequirementArg) -> str:
    doc = ctx.project.read("requirements", RequirementsDoc)
    req = next((r for r in (doc.requirements if doc else []) if r.id == a.id), None)
    if req is None:
        return f"No requirement {a.id}."
    analysis = ctx.test_analysis()
    state = analysis.requirements.get(a.id, "no test run") if analysis else "no test run"
    return (f"{req.id} {req.title} ({req.type}, {req.priority})\n{req.statement}\nAcceptance criteria:\n"
            + "\n".join(f"{i}. {c}" for i, c in enumerate(req.acceptance_criteria, 1)) + f"\nVerification: {state}")


def _design_element(ctx: ToolContext, a: ElementArg) -> str:
    design = ctx.project.read("design", DesignModel)
    if design is None:
        return "There is no design."
    name = a.name.removeprefix("class:").strip()
    for c in design.classes:
        if c.name == name:
            return c.model_dump_json(indent=1)
    for collection in (design.use_cases, design.sequences, design.components):
        for item in collection:
            if getattr(item, "id", None) == name or getattr(item, "name", None) == name:
                return item.model_dump_json(indent=1)
    names = [c.name for c in design.classes] + [u.id for u in design.use_cases] + [c.name for c in design.components]
    return f"No design element '{a.name}'. Known: {', '.join(names[:60])}"


def _validate_design(ctx: ToolContext, _: NoArgs) -> str:
    from .design_rules import check_design
    design = ctx.project.read("design", DesignModel)
    reqs = ctx.project.read("requirements", RequirementsDoc)
    if design is None or reqs is None:
        return "There is no design or no requirements."
    findings, _cov = check_design(design, reqs)
    return "\n".join(f"[{f.severity}] {f.message}" for f in findings if f.severity != "info") or "No errors or warnings."


def _trace_impact(ctx: ToolContext, a: RefArg) -> str:
    from .codetrace import impact
    trace = ctx.trace()
    if a.ref not in {n["id"] for n in trace["nodes"]}:
        return f"'{a.ref}' is not in the trace graph."
    result = impact(trace, [a.ref])
    # Labels next to ids ("UC-5 Borrow a copy"): an agent can only follow up on elements it can recognise.
    return "\n".join(f"{kind}: " + ", ".join(f"{i['id']}{' ' + i['label'] if i.get('label') and i['label'] != i['id'] else ''} "
                                             f"({i['relation']})" for i in items[:15])
                     for kind, items in result["affected"].items() if items) or "Nothing linked."


def _drift(ctx: ToolContext, _: NoArgs) -> str:
    from .drift import compare_design_code, parse_sources
    design = ctx.project.read("design", DesignModel)
    if design is None:
        return "There is no design."
    src = {p: t for p, t in ctx.sources().items() if p.endswith(".py") and not p.startswith("tests/")}
    items = [i for i in compare_design_code(design, parse_sources(src)) if i.severity != "info"]
    return "\n".join(f"[{i.severity}] {i.kind}: {i.detail}" for i in items[:40]) or "Code and design match (structure)."


def _preflight(ctx: ToolContext, _: NoArgs) -> str:
    report = ctx.project.read("preflight", PreflightReport)
    if report is None:
        return "No preflight has run."
    issues = "\n".join(f"[{i.severity}] {i.kind}: {i.detail}" for i in report.issues) or "No issues."
    return f"ok={report.ok} environment={report.environment} python={report.python}\n" + issues


TOOLS: dict[str, ToolSpec] = {t.name: t for t in [
    ToolSpec("read_file", "Read a file of the generated application, or only one class/function/method of a Python file "
             "with 'symbol' (long files are cut off).", ReadArg, _read_file, 4),
    ToolSpec("list_files", "List the files of the generated application.", NoArgs, _list_files, 1),
    ToolSpec("symbols", "Classes, bases and methods of one Python file (AST, no execution).", PathArg, _symbols, 4),
    ToolSpec("test_failures", "The latest test run grouped into root causes (deterministic analysis).", NoArgs, _test_failures, 1),
    ToolSpec("failure_group", "Details of one root cause: evidence, tests, requirements, a representative traceback.", GroupArg, _failure_group, 3),
    ToolSpec("requirement", "A requirement with its acceptance criteria and its current verification state.", RequirementArg, _requirement, 4),
    ToolSpec("design_element", "One element of the approved design model (class, use case, sequence, component).", ElementArg, _design_element, 4),
    ToolSpec("validate_design", "Run the deterministic design rules on the current design (errors and warnings).", NoArgs, _validate_design, 1),
    ToolSpec("trace_impact", "Artefacts linked to a requirement, use case, class or file in the trace graph.", RefArg, _trace_impact, 3),
    ToolSpec("drift", "Structural differences between the design and the current code (AST comparison).", NoArgs, _drift, 1),
    ToolSpec("preflight", "The latest dependency preflight of the test environment.", NoArgs, _preflight, 1),
]}

# Least privilege: each agent sees only the tools its job needs. No agent has a write, shell or network tool.
PERMISSIONS: dict[str, tuple[str, ...]] = {
    "tester": ("test_failures", "failure_group", "read_file", "list_files", "symbols", "requirement", "design_element", "preflight"),
    "engineer": ("read_file", "list_files", "symbols", "design_element", "requirement", "drift"),
    "architect": ("validate_design", "design_element", "requirement", "trace_impact"),
}


def _with_timeout(handler: Callable[[ToolContext, Any], str], ctx: ToolContext, args: Any) -> str:
    """Run one read-only tool in its own daemon thread. A tool that hangs is abandoned after TOOL_TIMEOUT_S and can never
    block the tools of later calls (a shared, small pool did: every later call queued behind it and timed out)."""
    import threading
    box: dict[str, Any] = {}

    def target() -> None:
        try:
            box["value"] = handler(ctx, args)
        except BaseException as e:   # reported to the caller, never lost in the thread
            box["error"] = e

    thread = threading.Thread(target=target, name="wingman-tool", daemon=True)
    thread.start()
    thread.join(TOOL_TIMEOUT_S)
    if thread.is_alive():
        raise FutureTimeout()
    if "error" in box:
        raise box["error"]
    return box["value"]


class ToolChoice(BaseModel):
    """What the model returns at each step (the allowed names are narrowed per agent in `choice_schema`)."""

    tool: str = Field(description="The tool to call next, or 'done' when you have what you need.")
    args_json: str = Field(description='The arguments as a JSON object, e.g. {"path": "pkg/services.py"}; "{}" for none.')


def choice_model(agent: str) -> type[BaseModel]:
    """A ToolChoice whose `tool` field only admits this agent's tools and 'done' (enforced by the JSON schema)."""
    from typing import Literal
    allowed = tuple(["done", *PERMISSIONS.get(agent, ())])
    return type(f"ToolChoice_{agent}", (BaseModel,), {
        "__annotations__": {"tool": Literal[allowed], "args_json": str},  # type: ignore[valid-type]
        "tool": Field(description="The tool to call next, or 'done' when you have what you need."),
        "args_json": Field(description='The arguments as a JSON object, e.g. {"path": "pkg/services.py"}; "{}" for none.'),
    })


def describe(agent: str) -> str:
    """The tool catalogue shown to the agent: names, purposes and argument schemas."""
    lines = []
    for name in PERMISSIONS.get(agent, ()):
        spec = TOOLS[name]
        props = spec.args.model_json_schema().get("properties", {})
        args = ", ".join(f"{k}: {v.get('description', v.get('type', ''))}" for k, v in props.items()) or "no arguments"
        lines.append(f"- {name}({args}): {spec.description}")
    return "\n".join(lines)


@dataclass
class Toolbox:
    """One agent's tools for one investigation: permissions, limits and the record of every call."""

    agent: str
    ctx: ToolContext
    emit: Callable[[dict[str, Any]], None]
    max_steps: int = 4
    calls: dict[str, int] = field(default_factory=dict)
    log: list[dict[str, Any]] = field(default_factory=list)

    @property
    def allowed(self) -> tuple[str, ...]:
        return PERMISSIONS.get(self.agent, ())

    def run(self, tool: str, args_json: str, selected_by: str = "model") -> str:
        """Validate and execute one call. Never raises: problems come back as the observation."""
        started = time.monotonic()
        status, result, args = "ok", "", {}
        spec = TOOLS.get(tool)
        if spec is None or tool not in self.allowed:
            status, result = "rejected", f"Tool '{tool}' is not available to the {self.agent}. Allowed: {', '.join(self.allowed)}."
        elif self.calls.get(tool, 0) >= spec.max_calls:
            status, result = "rejected", f"The limit of {spec.max_calls} call(s) to {tool} is reached."
        else:
            try:
                decoded = json.loads(args_json or "{}")
                if not isinstance(decoded, dict):   # a list or a string: refused, and never logged as arguments
                    raise ValueError("arguments must be a JSON object")
                args = decoded
                parsed = spec.args.model_validate(args)
            except (ValueError, ValidationError) as e:
                status, result = "rejected", f"Invalid arguments for {tool}: {str(e)[:300]}"
            else:
                self.calls[tool] = self.calls.get(tool, 0) + 1
                try:
                    from ..assistant import redact
                    raw = redact(_with_timeout(spec.handler, self.ctx, parsed))
                    # Handlers clip their own long output with a hint on how to read more; this is the safety net.
                    result = raw if len(raw) <= MAX_RESULT_CHARS + 400 else _clip(raw)
                except FutureTimeout:
                    status, result = "error", f"{tool} did not finish within {TOOL_TIMEOUT_S:g} s."
                except Exception as e:  # a tool failure is an observation, not a crash of the agent's job
                    status, result = "error", f"{tool} failed: {e.__class__.__name__}: {str(e)[:200]}"
        entry = {"agent": self.agent, "tool": tool, "args": args, "status": status, "selected_by": selected_by,
                 "chars": len(result), "seconds": round(time.monotonic() - started, 3)}
        self.log.append(entry)
        self.emit({"type": "tool", **entry, "path": str(args.get("path") or args.get("key") or args.get("id")
                                                       or args.get("name") or args.get("ref") or "")})
        return result
