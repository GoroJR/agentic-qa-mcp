#!/usr/bin/env python3
"""PreToolUse hook: price a generation before it runs, and ask first.

Generating a suite spends real money, and the amount is invisible at the moment
of the call - which is how a $20 balance disappears into runs nobody decided to
make. This prices the call from its actual acceptance criteria and returns
permissionDecision "ask", so the confirmation prompt carries the number.

TWO RULES THIS HOOK OBEYS

1. It never blocks generation because of its own failure. A cost estimate that
   stops work is worse than no estimate, so every internal error exits 0 and
   lets the normal permission flow continue. The only thing a broken estimator
   should cost you is the estimate.

2. It makes no network call. count_tokens would be more accurate and is free,
   but it would add latency and a failure mode to every generation. The offline
   figure is good enough to decide with; run `python -m evals.estimate_cost`
   by hand when you want exact input counts.

Reads the hook payload on stdin, writes one JSON object to stdout, exits 0.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent

# Above this, say so loudly. A single suite should cost cents; a dollar means
# something is wrong - a huge ticket, a repeat loop, or the wrong model.
LOUD_ABOVE_USD = 0.50


def allow_silently() -> None:
    """Exit without an opinion: the tool call goes through the normal flow."""
    sys.exit(0)


def ask(reason: str) -> None:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": reason,
        }
    }))
    sys.exit(0)


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        allow_silently()

    tool = payload.get("tool_name", "")
    tool_input = payload.get("tool_input", {}) or {}

    ac_text = (tool_input.get("ac_text") or "").strip()
    if not ac_text:
        # Nothing to price. Image-only or malformed calls fall through rather
        # than being guessed at.
        allow_silently()

    sys.path.insert(0, str(REPO))
    try:
        from evals.estimate_cost import estimate_generation, estimate_strategy
    except Exception:
        allow_silently()

    is_strategy = "strategy" in tool
    # A synthetic case: the estimator wants min_cases, and a caller asking for
    # cases from raw AC has not said how many. One per criterion, floored at 10,
    # matches what the generators actually produce.
    criteria = ac_text.count("AC")
    case = {
        "acceptance_criteria": ac_text,
        "min_cases": max(criteria, 10),
        "expected_scenarios": [],
    }

    try:
        model = tool_input.get("model") or "claude-sonnet-5-6"
        if is_strategy:
            estimates = [estimate_strategy(case, model)]
        else:
            # The caller names one framework; price that one, not both.
            framework = (tool_input.get("framework") or "v1").lower()
            estimates = [estimate_generation(case, framework, model)]
    except Exception:
        allow_silently()

    low = sum(e.cost_range()[0] for e in estimates)
    mid = sum(e.cost_range()[1] for e in estimates)
    high = sum(e.cost_range()[2] for e in estimates)
    tokens_in = sum(e.input_tokens for e in estimates)

    what = "test strategy" if is_strategy else f"test cases ({estimates[0].label.split()[-1]})"
    lines = [
        f"About to generate {what} on {estimates[0].model}.",
        "",
        f"  acceptance criteria   {criteria} line(s), ~{tokens_in:,} input tokens",
        f"  estimated cost        ${mid:.3f}   (range ${low:.3f} to ${high:.3f})",
        "",
        "Thinking cannot be disabled on this model and is billed as output, so",
        "the range is wide and the JSON you get back is the minority of the bill.",
        "Input tokens are estimated offline, not counted.",
    ]
    if high >= LOUD_ABOVE_USD:
        lines += [
            "",
            f"  NOTE: the high end is ${high:.2f}. A single suite should cost cents -",
            "  check the ticket size, the model, and whether this is a repeat run.",
        ]

    ask("\n".join(lines))


if __name__ == "__main__":
    main()
