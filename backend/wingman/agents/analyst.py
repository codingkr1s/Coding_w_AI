"""Requirements Analyst (P1): clarifying questions, requirements document, revisions."""

from __future__ import annotations

from ..models.requirements import (
    ClarificationRound,
    Clarifications,
    Requirement,
    RequirementsDoc,
    RequirementsRevision,
)
from ..models.requirements_ai import RequirementSuggestionOut, RequirementsReviewOut
from .base import Agent, as_json, block, prompt


class RequirementsAnalyst(Agent):
    name = "analyst"
    title = "Requirements Analyst"

    async def clarify(self, description: str, clarifications: Clarifications, round_no: int) -> ClarificationRound:
        self.activity("Looking for ambiguities in your description")
        asked = sum(len(r.questions) for r in clarifications.rounds)
        parts = [block("Product description from the developer", f'"""\n{description}\n"""')]
        if clarifications.rounds:
            parts.append(block("Questions asked so far, with the developer's answers", qa_text(clarifications)))
        parts.append(f"This is clarification round {round_no}. Number new questions from Q{asked + 1}.")
        return await self.ask(f"analyst.clarify.r{round_no}", prompt("analyst_clarify"), "\n".join(parts),
                              ClarificationRound)

    async def draft(self, description: str, clarifications: Clarifications) -> RequirementsDoc:
        self.activity("Writing the requirements document")
        content = "\n".join([
            block("Product description from the developer", f'"""\n{description}\n"""'),
            block("Clarifying questions and answers", qa_text(clarifications) or "(none)"),
        ])
        return await self.ask("analyst.draft", prompt("analyst_draft"), content, RequirementsDoc, max_tokens=16000)

    async def revise(self, doc: RequirementsDoc, instruction: str, next_id: int) -> RequirementsRevision:
        self.activity("Updating the requirements")
        content = "\n".join([
            block("Current requirements document", as_json(doc)),
            block("Change requested by the developer", f'"""\n{instruction}\n"""'),
            f"The next free id is REQ-{next_id}.",
        ])
        return await self.ask("analyst.revise", prompt("analyst_revise"), content, RequirementsRevision,
                              max_tokens=16000)

    async def answer(self, doc: RequirementsDoc | None, clarifications: Clarifications, question: str) -> str:
        self.activity("Thinking about your question")
        parts = []
        if doc:
            parts.append(block("Requirements document", as_json(doc)))
        if clarifications.rounds:
            parts.append(block("Clarifying questions and answers", qa_text(clarifications)))
        parts.append(block("Developer's question", f'"""\n{question}\n"""'))
        return await self.ask("analyst.answer", prompt("analyst_answer"), "\n".join(parts), max_tokens=4000)

    # --- context-aware help; these only read, changes come back as proposals -------------------

    async def explain_requirement(self, doc: RequirementsDoc, clarifications: Clarifications, requirement_id: str,
                                  mode: str, extra: str = "") -> str:
        self.activity(f"Looking at {requirement_id}")
        parts = _context_blocks(doc, clarifications, requirement_id)
        parts.append(block("Task", ASSIST_MODES.get(mode, "Answer the developer's question about the requirement in focus.")))
        if extra:
            parts.append(block("Developer's message", f'"""\n{extra}\n"""'))
        return await self.ask(f"analyst.assist.{mode}", prompt("analyst_answer"), "\n".join(parts), max_tokens=3000)

    async def suggest_requirement(self, doc: RequirementsDoc, clarifications: Clarifications, requirement_id: str,
                                  instruction: str) -> RequirementSuggestionOut:
        self.activity(f"Drafting a clearer version of {requirement_id}")
        parts = _context_blocks(doc, clarifications, requirement_id)
        parts.append(block("What the developer wants", f'"""\n{instruction}\n"""'))
        return await self.ask("analyst.suggest", prompt("analyst_suggest"), "\n".join(parts), RequirementSuggestionOut,
                              max_tokens=4000)

    async def review_document(self, doc: RequirementsDoc, clarifications: Clarifications) -> RequirementsReviewOut:
        self.activity("Reviewing the requirements")
        return await self.ask("analyst.review", prompt("analyst_review"),
                              "\n".join(_context_blocks(doc, clarifications, None)), RequirementsReviewOut,
                              max_tokens=8000)


def qa_text(clarifications: Clarifications) -> str:
    lines = []
    for round_ in clarifications.rounds:
        answers = {a.question_id: a for a in round_.answers}
        for q in round_.questions:
            answer = answers.get(q.id)
            if answer is None:
                reply = "(not answered yet)"
            elif answer.used_default:
                reply = f"{q.default} (developer accepted the default)"
            else:
                reply = answer.answer
            lines.append(f"{q.id}: {q.question}\n   Answer: {reply}")
    return "\n".join(lines)


ASSIST_MODES = {
    "explain": "Explain this requirement in plain language: what it means for the person using the product, what it does not cover, and why its acceptance criteria are written the way they are.",
    "check": "Check this requirement for missing details: unclear wording, untestable phrases, missing edge cases or missing acceptance criteria. List concrete gaps; do not rewrite it.",
    "impact": "Describe what would change if this requirement were modified or removed: which other requirements depend on it or overlap with it, and which later artefacts (design, code, tests) are likely affected. Say where you are inferring.",
}


def focus_requirement(doc: RequirementsDoc, requirement_id: str) -> Requirement:
    return next(r for r in doc.requirements if r.id == requirement_id)


def _context_blocks(doc: RequirementsDoc, clar: Clarifications, requirement_id: str | None) -> list[str]:
    parts = [block("Requirements document", as_json(doc))]
    if requirement_id:
        parts.append(block("Requirement in focus", as_json(focus_requirement(doc, requirement_id))))
    if clar.rounds:
        parts.append(block("Clarifying questions and answers", qa_text(clar)))
    return parts
