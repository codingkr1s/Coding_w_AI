"""Design Reviewer (P3): deterministic rule checks plus a semantic LLM review."""

from __future__ import annotations

from ..models.design import DesignModel
from ..models.requirements import RequirementsDoc
from ..models.review import Finding, LLMReview, ReviewReport
from ..tools.design_rules import check_design
from .base import Agent, as_json, block, prompt


class DesignReviewer(Agent):
    name = "reviewer"
    title = "Design Reviewer"
    previous_verdicts: dict[str, tuple[str, str]] = {}

    async def review(self, design: DesignModel, requirements: RequirementsDoc, *, semantic: bool = True,
                     previous: list[Finding] | None = None) -> ReviewReport:
        """Rule checks always run (deterministic, free). The LLM review only runs when `semantic` is True."""
        self.activity("Checking coverage and cross-diagram consistency")
        findings, coverage = check_design(design, requirements)
        summary = _rule_summary(findings)
        if semantic:
            self.activity("Reviewing the design against the requirements")
            rule_text = "\n".join(f"- [{f.severity}] {f.message}" for f in findings) or "(no rule findings)"
            content = "\n".join([
                block("Requirements", as_json(requirements)),
                block("Design model", as_json(design)),
                block("Rule-based findings (already reported)", rule_text),
                *([block("Earlier AI findings to re-check against the current design", "\n".join(
                    f"- {f.id} [{f.severity}/{f.category}] {f.message} (elements: {', '.join(f.elements) or '-'})"
                    for f in previous))] if previous else []),
            ])
            llm: LLMReview = await self.ask("reviewer.review", prompt("reviewer"), content, LLMReview, max_tokens=8000)
            findings += [
                Finding(id=f"L-{i}", source="llm", **f.model_dump())
                for i, f in enumerate(llm.findings, start=1)
            ]
            summary = llm.summary or summary
            self.previous_verdicts = {v.id: (v.verdict, v.evidence) for v in llm.previous}
        return ReviewReport(findings=findings, summary=summary, coverage=coverage)


def _rule_summary(findings: list[Finding]) -> str:
    errors = sum(f.severity == "error" for f in findings)
    warnings = sum(f.severity == "warning" for f in findings)
    if not errors and not warnings:
        return "All rule-based checks passed."
    return f"Rule-based checks: {errors} error(s), {warnings} warning(s)."
