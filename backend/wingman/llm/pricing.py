"""Token prices used for the cost meter. Update when prices change."""

from __future__ import annotations

from datetime import date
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


# --- Google Gemini ---------------------------------------------------------------------------
# USD per million tokens, paid tier, standard (non-batch) text prices. Source: the Gemini API
# pricing page, checked 2026-11-05. Output prices include thinking tokens. Models that are not
# listed report cost_known=False instead of a guessed price. The free tier is not modelled:
# the meter shows what the paid tier would cost.
#
# Entry: (input, output), or a dict for models with a price change or prompt-size tiers:
#   {"until": "YYYY-MM-DD", "now": (in, out), "after": (in, out)}   promotional price until a date
#   {"long_over": tokens, "short": (in, out), "long": (in, out)}      prompt-size tiers
GEMINI_PRICES: dict[str, Any] = {
    "gemini-4-argon": {"until": "2026-11-30", "now": (2.0, 10.0), "after": (4.0, 20.0)},
    "gemini-3.8-flash": {"until": "2026-12-31", "now": (0.75, 3.75), "after": (1.50, 7.50)},
    "gemini-3.6-flash": {"until": "2026-12-31", "now": (0.75, 3.75), "after": (1.50, 7.50)},
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.1-pro-preview": {"long_over": 200_000, "short": (2.0, 12.0), "long": (4.0, 18.0)},
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-3-flash-preview": (0.50, 3.00),
    "gemini-2.5-pro": {"long_over": 200_000, "short": (1.25, 10.0), "long": (2.50, 15.0)},
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
}


def gemini_cost(model: str, input_tokens: int, output_tokens: int, today: date | None = None) -> float | None:
    """Estimated USD for one call, or None when the model's price is unknown."""
    entry = GEMINI_PRICES.get(model.removeprefix("models/"))
    if entry is None:
        return None
    if isinstance(entry, dict):
        if "until" in entry:
            expired = (today or date.today()) > date.fromisoformat(entry["until"])
            price_in, price_out = entry["after" if expired else "now"]
        else:
            price_in, price_out = entry["long" if input_tokens > entry["long_over"] else "short"]
    else:
        price_in, price_out = entry
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000
