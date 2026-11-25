"""Tester (P5): requirement-driven pytest generation, failure diagnosis with read-only tools."""

from __future__ import annotations

from ..models.code import Diagnosis, TestReport, TestSuite
from ..models.design import DesignModel
from ..models.requirements import RequirementsDoc
from ..tools.registry import Toolbox
from ..tools.codegen import import_path, module_map, package_name, skeleton
import re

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

    async def write_tests_for(self, design: DesignModel, requirements: RequirementsDoc, entry_note: str,
                              target_ids: list[str], module_path: str) -> TestSuite:
        """Incremental: tests only for the given requirements, as one new module. Existing tests stay untouched."""
        self.activity(f"Writing tests for {', '.join(target_ids)}")
        mapping = module_map(design)
        targets = requirements.model_copy(update={"requirements": [r for r in requirements.requirements if r.id in target_ids]})
        parts = [
            block("Package", package_name(design)),
            block("Tech stack", design.tech_stack.model_dump_json(indent=1)),
            block("Requirements to test (ONLY these)", as_json(targets)),
            block("Design contract", skeleton(design, list(mapping))),
            block("Import paths", "\n".join(f"{n}: from {import_path(p)} import {n}" for n, p in mapping.items())),
            block("Application entry", entry_note),
        ]
        from ..tools.change_scope import boundary_hints
        hints = boundary_hints(targets.requirements)
        if hints:  # rules with a numeric limit: the boundary and both sides of it (deterministic, from the text)
            parts.append(block("Boundary cases to cover", "\n".join(f"- {h}" for h in hints)))
        parts.append(block("Output", f"Return exactly one file, {module_path}. Tag every test with its requirement id."))
        return await self.ask("tester.increment", prompt("tester"), "\n".join(parts), TestSuite, max_tokens=12000)

    async def improve_tests(self, design: DesignModel, requirements: RequirementsDoc, entry_note: str, gaps: list[str],
                            existing: list[str], module_path: str) -> TestSuite:
        """Close specific, deterministically found gaps with new tests (one module). Existing tests stay untouched."""
        self.activity(f"Writing tests for {len(gaps)} verification gap(s)")
        mapping = module_map(design)
        wanted = {r for g in gaps for r in re.findall(r"REQ-\d+", g)}
        reqs = requirements.model_copy(update={"requirements": [r for r in requirements.requirements if r.id in wanted]
                                               or requirements.requirements})
        parts = [
            block("Package", package_name(design)),
            block("Tech stack", design.tech_stack.model_dump_json(indent=1)),
            block("Application entry", entry_note),
            block("Gaps to close (from the analysis)", "\n".join(f"- {g}" for g in gaps)),
            block("Requirements involved", as_json(reqs)),
            block("Design contract", skeleton(design, list(mapping))),
            block("Import paths", "\n".join(f"{n}: from {import_path(p)} import {n}" for n, p in mapping.items())),
            block("Existing tests (do not repeat)", "\n".join(existing[:80]) or "(none)"),
            block("Output", f"Return exactly one file, {module_path}."),
        ]
        return await self.ask("tester.improve", prompt("tester_improve"), "\n".join(parts), TestSuite, max_tokens=12000)

    async def diagnose(self, design: DesignModel, requirements: RequirementsDoc, report: TestReport,
                       tools: Toolbox, sources: dict[str, str], bug_report: str = "",
                       test_sources: dict[str, str] | None = None, analysis: str = "") -> Diagnosis:
        failed = [c for c in report.cases if c.outcome in ("failed", "error")]
        failures = "\n\n".join(
            f"{c.id} ({', '.join(c.requirement_ids) or 'no requirement'})\n{c.message}\n{c.traceback[-1500:]}"
            for c in failed[:8])
        observations = await self.investigate(
            "Find the cause of these failing tests (or of the reported bug) so you can diagnose it and propose a fix.\n"
            + (bug_report + "\n\n" if bug_report else "") + failures, tools)
        wanted = {r for c in failed for r in c.requirement_ids}
        parts = [
            *([block("Bug report from the developer", f'"""\n{bug_report}\n"""')] if bug_report else []),
            block("Failing tests", failures or "(none: the existing tests do not reproduce the problem)"),
            block("Requirements involved", as_json(requirements.model_copy(update={
                "requirements": [r for r in requirements.requirements if r.id in wanted] or requirements.requirements}))),
            block("Design contract", skeleton(design, list(module_map(design)))),
            block("Files you looked at", observations or "\n\n".join(
                f"#### {p}\n{t[:5000]}" for p, t in list(sources.items())[:8])),
            *([block("Source of the failing tests", "\n\n".join(
                f"#### {p}\n{t[:6000]}" for p, t in list(test_sources.items())[:4]))] if test_sources else []),
            *([block("Deterministic failure analysis (Wingman, no AI)", analysis)] if analysis else []),
        ]
        self.activity("Diagnosing the failures")
        return await self.ask("tester.diagnose", prompt("tester_diagnose"), "\n".join(parts), Diagnosis,
                              max_tokens=16000)

