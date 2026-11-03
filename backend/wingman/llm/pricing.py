"""Token prices used for the cost meter. Update when prices change."""

from __future__ import annotations

from typing import Any

# USD per million tokens: (input, output). Source: Anthropic price list, Oct 2026.
ANTHROPIC_PRICES: dict[str, tuple[float, float]] = {
    "claude-fable-5-1": (10.0, 50.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}

CACHE_WRITE_FACTOR = 1.25
CACHE_READ_FACTOR = 0.10


def anthropic_cost(model: str, usage: Any) -> float:
    prices = ANTHROPIC_PRICES.get(model)
    if prices is None:
        return 0.0
    price_in, price_out = prices
    cache_write = getattr(usage, "cache_creation_input_tokens", 0) or 0
    cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
    input_cost = (
        usage.input_tokens + cache_write * CACHE_WRITE_FACTOR + cache_read * CACHE_READ_FACTOR
    ) * price_in
    return (input_cost + usage.output_tokens * price_out) / 1_000_000
