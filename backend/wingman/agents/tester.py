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
                          missing: list[str] | None = None, fix: list[str] | None = None) -> TestSuite:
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
        if fix:
            parts.append(block("Required: your previous suite does not match the generated code",
                               "Checked statically against the generated code:\n" + "\n".join(f"- {i}" for i in fix[:30])
                               + "\nReturn the full suite again; import and call only what the generated public "
                               "interface (under Application entry) defines, with its exact parameters. Keep every "
                               "requirement and criterion marker and every check the acceptance criteria ask for."))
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
                       test_sources: dict[str, str] | None = None, analysis: str = "", context: str = "",
                       feedback: str = "", decision: str = "", investigate_steps: int | None = None) -> Diagnosis:
        """`context`: the complete definitions on the failing path (tools/patching.repair_context), always shown in
        full; `feedback`: what earlier candidates for these failures did (so a retry is a different question, not a
        repeated call); `decision`: the developer's answer to an ambiguity."""
        failed = [c for c in report.cases if c.outcome in ("failed", "error")]
        shown_failures = failed[:20]
        failures = "\n\n".join(
            f"{c.id} ({', '.join(c.requirement_ids) or 'no requirement'})\n{c.message}\n{c.traceback[-2500:]}"
            for c in shown_failures) + (f"\n\n(+{len(failed) - 20} more failing tests not shown)" if len(failed) > 20 else "")
        observations = ""
        if investigate_steps != 0:
            goal = ("Find the cause of these failing tests (or of the reported bug) so you can diagnose it and propose a "
                    "fix.\n" + (bug_report + "\n\n" if bug_report else "") + failures)
            if context:
                goal += "\n\nThe complete source on the failing path is already provided; look only for what is missing."
            observations = await self.investigate(goal, tools, max_steps=investigate_steps)
        wanted = {r for c in failed for r in c.requirement_ids}
        source_block = context or "\n\n".join(f"#### {p}\n{t}" for p, t in list(sources.items())[:8])
        parts = [
            *([block("Bug report from the developer", f'"""\n{bug_report}\n"""')] if bug_report else []),
            block("Failing tests", failures or "(none: the existing tests do not reproduce the problem)"),
            block("Requirements involved", as_json(requirements.model_copy(update={
                "requirements": [r for r in requirements.requirements if r.id in wanted] or requirements.requirements}))),
            block("Design contract", skeleton(design, list(module_map(design)))),
            block("Source on the failing path (complete definitions; the 'NN| ' line numbers are not part of the file)",
                  source_block),
            *([block("What you looked up", observations)] if observations else []),
            *([block("Source of the failing tests", "\n\n".join(
                f"#### {p}\n{t}" for p, t in list(test_sources.items())[:4]))] if test_sources and not context else []),
            *([block("Deterministic failure analysis (Wingman, no AI)", analysis)] if analysis else []),
            *([block("Earlier candidates for these failures (do not repeat them)", feedback)] if feedback else []),
            *([block("Developer decision (binding)", decision)] if decision else []),
        ]
        self.activity("Diagnosing the failures")
        return await self.ask("tester.diagnose", prompt("tester_diagnose"), "\n".join(parts), Diagnosis,
                              max_tokens=16000)

