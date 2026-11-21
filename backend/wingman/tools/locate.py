"""Deterministic search: which requirements does a free-text bug report or change request talk about?

Word overlap between the text and each requirement (title, statement, acceptance criteria), with an explicit id
mention ("REQ-4") winning outright. No LLM: the result is a starting point the developer sees, not a verdict.
"""

from __future__ import annotations

import re

from ..models.requirements import RequirementsDoc

_STOP = {
    "the", "and", "for", "with", "that", "this", "when", "then", "given", "shall", "system", "user", "users", "should",
    "must", "can", "not", "are", "is", "be", "it", "of", "to", "in", "a", "an", "on", "or", "as", "if", "by", "at",
    "from", "but", "does", "do", "was", "were", "has", "have", "will", "into", "after", "before", "there", "their",
    "they", "them", "its", "also", "only", "any", "all", "some", "one", "more", "than", "which", "what", "why", "how",
}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9]+", text.lower()) if w not in _STOP and len(w) > 2}


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def relevant_requirements(doc: RequirementsDoc | None, text: str, limit: int = 3) -> list[tuple[str, float]]:
    """(requirement id, score) pairs, best first. Explicit ids score 1.0; otherwise the share of matched query stems."""
    if doc is None or not text.strip():
        return []
    explicit = set(re.findall(r"REQ-\d+", text))
    query = {_stem(w) for w in _words(text)}
    scored: list[tuple[str, float]] = []
    for req in doc.requirements:
        if req.id in explicit:
            scored.append((req.id, 1.0))
            continue
        if not query:
            continue
        body = {_stem(w) for w in _words(" ".join([req.title, req.statement, *req.acceptance_criteria]))}
        hits = len(query & body)
        if hits:
            scored.append((req.id, round(hits / len(query), 3)))
    scored.sort(key=lambda item: (-item[1], int(item[0].split("-")[1])))
    return scored[:limit]
