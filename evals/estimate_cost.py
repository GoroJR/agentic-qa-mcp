"""Estimate what an eval run costs before you pay for it.

THE THING THAT SURPRISES PEOPLE

On claude-sonnet-5-6 and claude-opus-5-6, thinking is always on and cannot be
turned off. Thinking tokens are billed as OUTPUT tokens, at the output rate.
So the JSON suite you can see is usually the MINORITY of what you pay for, and
an estimate built by counting the JSON is wrong by several times.

This tool models thinking explicitly, as a range, and says so in the output.
It would rather be visibly uncertain than confidently wrong.

INPUT IS COUNTED, NOT GUESSED, WHEN A KEY IS AVAILABLE

With ANTHROPIC_API_KEY set it calls the token-counting endpoint, which is free
and exact. Without one it falls back to a characters-per-token ratio and labels
every number as an estimate. Never trust the fallback to three significant
figures; it is there so the tool still works offline.

    python -m evals.estimate_cost --case real_formbricks_survey_status_menu
    python -m evals.estimate_cost --all --judge
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"

# USD per million tokens. Update from the pricing page, not from memory.
PRICES = {
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-6": (4.00, 20.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-haiku-5-5": (0.10, 0.50),
}

# Fallback only. Anthropic's tokenizer is not public, so this is a ratio
# measured on English prose plus JSON, and it is not reliable to better than
# about +/-15%. With a key, count_tokens replaces it entirely.
CHARS_PER_TOKEN = 3.6

# A generated case carries tc_id, layer, name, description, steps, expected,
# priority, ac_ref, comments and tier. steps and expected are prose and do most
# of the work. Measured against the shape of the schema, not invented.
JSON_TOKENS_PER_CASE = (90, 150, 240)

# Thinking, as a multiple of the visible JSON output. The wide band is honest:
# it depends on effort (default medium on these models) and on how much the
# model argues with itself about ambiguous criteria. This is the number to
# replace with a measurement from your own first run.
THINKING_MULTIPLE = (0.8, 2.0, 4.0)


@dataclass
class Estimate:
    label: str
    model: str
    input_tokens: int
    input_exact: bool
    json_low: int
    json_mid: int
    json_high: int

    def output_range(self) -> tuple[int, int, int]:
        """Visible JSON plus thinking, which is billed at the same rate."""
        return (
            int(self.json_low * (1 + THINKING_MULTIPLE[0])),
            int(self.json_mid * (1 + THINKING_MULTIPLE[1])),
            int(self.json_high * (1 + THINKING_MULTIPLE[2])),
        )

    def cost_range(self) -> tuple[float, float, float]:
        in_price, out_price = PRICES.get(self.model, PRICES["claude-sonnet-5-6"])
        in_cost = self.input_tokens / 1_000_000 * in_price
        return tuple(
            in_cost + out / 1_000_000 * out_price for out in self.output_range()
        )


def count_tokens(model: str, system: str, user: str) -> int | None:
    """Exact input tokens, free, when a key is configured."""
    if not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        return None
    try:
        import anthropic

        client = anthropic.Anthropic()
        result = client.messages.count_tokens(
            model=model,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return int(result.input_tokens)
    except Exception as exc:  # noqa: BLE001 - any failure falls back to the estimate
        print(f"  (count_tokens unavailable: {type(exc).__name__}; estimating)",
              file=sys.stderr)
        return None


def estimate_input(model: str, system: str, user: str) -> tuple[int, bool]:
    exact = count_tokens(model, system, user)
    if exact is not None:
        return exact, True
    return int((len(system) + len(user)) / CHARS_PER_TOKEN), False


def estimate_generation(case: dict, framework_id: str, model: str) -> Estimate:
    from src.frameworks import get_framework

    framework = get_framework(framework_id)
    ac = case["acceptance_criteria"]
    tokens, exact = estimate_input(model, framework.system_prompt, ac)

    # The case says how many scenarios a correct suite needs; generators
    # usually overshoot, so the high end assumes 1.6x.
    target = max(case.get("min_cases", 10), len(case.get("expected_scenarios", [])))
    return Estimate(
        label=f"generate {framework_id}",
        model=model,
        input_tokens=tokens,
        input_exact=exact,
        json_low=target * JSON_TOKENS_PER_CASE[0],
        json_mid=target * JSON_TOKENS_PER_CASE[1],
        json_high=int(target * 1.6) * JSON_TOKENS_PER_CASE[2],
    )


def estimate_strategy(case: dict, model: str) -> Estimate:
    from src.strategy import SYSTEM_PROMPT

    ac = case["acceptance_criteria"]
    tokens, exact = estimate_input(model, SYSTEM_PROMPT, ac)
    criteria = ac.count("AC")
    # A risk judgement plus a placement carries more prose per item than a test
    # case: four rationales, each a sentence.
    return Estimate(
        label="strategy",
        model=model,
        input_tokens=tokens,
        input_exact=exact,
        json_low=criteria * 180,
        json_mid=criteria * 320,
        json_high=criteria * 520,
    )


def estimate_judge(case: dict, model: str) -> Estimate:
    """The judge reads the AC and the whole generated suite back in."""
    from src.frameworks import get_framework

    target = max(case.get("min_cases", 10), len(case.get("expected_scenarios", [])))
    suite_chars = target * JSON_TOKENS_PER_CASE[1] * CHARS_PER_TOKEN
    user = case["acceptance_criteria"] + "x" * int(suite_chars)
    tokens, exact = estimate_input(model, get_framework("v1").system_prompt, user)
    return Estimate(
        label="judge",
        model=model,
        input_tokens=tokens,
        input_exact=exact,
        json_low=target * 40,
        json_mid=target * 80,
        json_high=target * 140,
    )


def money(value: float) -> str:
    return f"${value:,.4f}" if value < 0.01 else f"${value:,.3f}"


def render(estimates: list[Estimate], exact: bool) -> str:
    out = []
    out.append(f"{'step':<16}{'model':<20}{'in':>8}{'out (mid)':>11}"
               f"{'low':>10}{'expected':>11}{'high':>10}")
    out.append("-" * 86)
    totals = [0.0, 0.0, 0.0]
    for est in estimates:
        low, mid, high = est.cost_range()
        totals = [t + c for t, c in zip(totals, (low, mid, high))]
        out.append(
            f"{est.label:<16}{est.model:<20}{est.input_tokens:>8,}"
            f"{est.output_range()[1]:>11,}"
            f"{money(low):>10}{money(mid):>11}{money(high):>10}"
        )
    out.append("-" * 86)
    out.append(f"{'TOTAL':<16}{'':<20}{'':>8}{'':>11}"
               f"{money(totals[0]):>10}{money(totals[1]):>11}{money(totals[2]):>10}")
    out.append("")

    if exact:
        out.append("Input tokens: EXACT, from the count_tokens endpoint (free).")
    else:
        out.append(f"Input tokens: ESTIMATED at {CHARS_PER_TOKEN} chars/token - no API key set.")
        out.append("  Set ANTHROPIC_API_KEY and re-run for exact input counts.")
    out.append("")
    out.append("Output is the uncertain half, and thinking is why. On sonnet-5-6 and")
    out.append(f"opus-5-6 thinking cannot be disabled and is billed as output, at")
    out.append(f"{THINKING_MULTIPLE[0]}x to {THINKING_MULTIPLE[2]}x the visible JSON "
               f"({THINKING_MULTIPLE[1]}x expected).")
    out.append("So the JSON you can read is the minority of the bill. Replace that band")
    out.append("with your own measurement: response.usage.output_tokens after one run.")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--case", help="A golden case id.")
    parser.add_argument("--all", action="store_true", help="Every golden case.")
    parser.add_argument("--frameworks", default="v1,v2", help="Comma separated. Default v1,v2.")
    parser.add_argument("--model", default=os.getenv("CLAUDE_MODEL", "claude-sonnet-5-6"))
    parser.add_argument("--judge", action="store_true", help="Include the judge call.")
    parser.add_argument("--strategy", action="store_true", help="Include a strategy call.")
    args = parser.parse_args()

    if not args.case and not args.all:
        parser.error("give --case <id> or --all")

    paths = sorted(GOLDEN_DIR.glob("*.json")) if args.all else [GOLDEN_DIR / f"{args.case}.json"]
    if not args.all and not paths[0].exists():
        print(f"No golden case '{args.case}'. Available:", file=sys.stderr)
        for name in sorted(p.stem for p in GOLDEN_DIR.glob("*.json")):
            print(f"  {name}", file=sys.stderr)
        return 2

    estimates: list[Estimate] = []
    for path in paths:
        case = json.loads(path.read_text(encoding="utf-8"))
        for framework_id in [f.strip() for f in args.frameworks.split(",") if f.strip()]:
            est = estimate_generation(case, framework_id, args.model)
            if args.all:
                est.label = f"{path.stem[:10]} {framework_id}"
            estimates.append(est)
        if args.strategy:
            estimates.append(estimate_strategy(case, args.model))
        if args.judge:
            estimates.append(estimate_judge(case, args.model))

    exact = all(e.input_exact for e in estimates) if estimates else False
    print(render(estimates, exact))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
