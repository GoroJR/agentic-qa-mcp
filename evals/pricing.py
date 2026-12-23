"""One price table, imported by everything that quotes a cost.

It lived in two places and was empty in one of them. evals/run_evals.py
declared `PRICES: dict = {}` and never filled it, so cost_usd() returned None
for every model, judge_cost_usd was absent from every report ever written, and
the summary's cost column could not populate - a dead feature that looked live.
Meanwhile evals/estimate_cost.py grew its own correct copy, which is exactly how
two tables start disagreeing.

USD per million tokens, (input, output). Update from the pricing page, never
from memory - these move.
"""

from __future__ import annotations

PRICES: dict[str, tuple[float, float]] = {
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-opus-5-6": (4.00, 20.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-opus-5": (5.00, 25.00),
    "claude-haiku-5-5": (0.10, 0.50),
}


def price_for(model: str) -> tuple[float, float] | None:
    """Exact match only. A silent fallback to a cheaper model's rate would
    understate the bill, which is the one direction that matters."""
    return PRICES.get(model)
