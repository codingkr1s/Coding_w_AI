"""Tester (P5): requirement-driven pytest generation, failure diagnosis with read-only tools."""

from __future__ import annotations

from ..models.code import Diagnosis, TestReport, TestSuite
from ..models.design import DesignModel
from ..models.requirements import RequirementsDoc
from ..tools.agent_tools import MAX_STEPS, ProjectTools, ToolCall
from ..tools.codegen import import_path, module_map, package_name, skeleton
from .base import Agent, as_json, block, prompt


class Tester(Agent):
    name = "tester"
    title = "Tester"

    async def write_tests(self, design: DesignModel, requirements: RequirementsDoc, entry_note: str,
                          missing: list[str] | None = None) -> TestSuite:
        self.activity("Deriving tests from acceptance criteria and sequence scenarios")
        mapping = module_map(design)
        parts = [
            block("Package", package_name(design)),
            block("Tech stack", design.tech_stack.model_dump_json(indent=1)),
            block("Requirements with acceptance criteria", as_json(requirements)),
            block("Design contract", skeleton(design, list(mapping))),
            block("Import paths", "\n".join(f"{n}: from {import_path(p)} import {n}" for n, p in mapping.items())),
            block("Scenarios (sequence diagrams)", "\n".join(
                f"{s.id} {s.title} (use cases {', '.join(s.use_case_ids)}):\n" + "\n".join(
                    f"  {st.kind} {st.source} -> {st.target}: {st.text}" for st in s.steps) for s in design.sequences)),
            block("Application entry", entry_note),
        ]
        if missing:
            parts.append(block("Required", "Your previous suite had no test for: " + ", ".join(missing)
                               + ". Return the full suite again including tests for these."))
        return await self.ask("tester.suite", prompt("tester"), "\n".join(parts), TestSuite, max_tokens=24000)

    async def diagnose(self, design: DesignModel, requirements: RequirementsDoc, report: TestReport,
                       tools: ProjectTools, sources: dict[str, str]) -> Diagnosis:
        failed = [c for c in report.cases if c.outcome in ("failed", "error")]
        failures = "\n\n".join(
            f"{c.id} ({', '.join(c.requirement_ids) or 'no requirement'})\n{c.message}\n{c.traceback[-1500:]}"
            for c in failed[:8])
        observations = await self._investigate(failures, tools)
        wanted = {r for c in failed for r in c.requirement_ids}
        parts = [
            block("Failing tests", failures or "(none)"),
            block("Requirements involved", as_json(requirements.model_copy(update={
                "requirements": [r for r in requirements.requirements if r.id in wanted] or requirements.requirements}))),
            block("Design contract", skeleton(design, list(module_map(design)))),
            block("Files you looked at", observations or "\n\n".join(
                f"#### {p}\n{t[:5000]}" for p, t in list(sources.items())[:8])),
        ]
        self.activity("Diagnosing the failures")
        return await self.ask("tester.diagnose", prompt("tester_diagnose"), "\n".join(parts), Diagnosis,
                              max_tokens=16000)

    async def _investigate(self, failures: str, tools: ProjectTools) -> str:
        seen: list[str] = []
        for _ in range(MAX_STEPS):
            content = block("Failing tests", failures) + block("Observations so far", "\n\n".join(seen) or "(none)")
            call: ToolCall = await self.ask("tester.tools", prompt("tester_tools"), content, ToolCall, max_tokens=500)
            if call.tool == "done":
                break
            seen.append(f"#### {call.tool} {call.path}\n{tools.run(call)}")
        return "\n\n".join(seen)
