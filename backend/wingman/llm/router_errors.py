"""Errors shared by the router and the budget guard (kept separate to avoid an import cycle)."""


class LLMUnavailableError(Exception):
    """No model in the agent's chain could complete the request (or the budget forbids the next call)."""
