"""Produce a test STRATEGY for a ticket, not more test cases.

WHY THIS IS A SEPARATE ARTIFACT

The generator answers "what could I test here?" and answers it exhaustively.
Exhaustiveness is a mid-level virtue: it treats every acceptance criterion as
equally important, puts every case at the same altitude, and stops at the edge
of the ticket.

What a senior hands a team instead:

  1. RISK RANKING    - which criteria actually matter, and why
  2. PLACEMENT       - the cheapest level that can detect each failure
  3. BLAST RADIUS    - what else this change touches, as questions
  4. DO NOT WRITE    - what to skip, and what covers it instead
  5. EXIT CRITERIA   - when testing this feature is done

THE DESIGN DECISION THAT MATTERS

The model supplies JUDGEMENTS (how bad, how likely, would it fail loudly).
The code computes the SCORE and the RANKING. Models are inconsistent at
arithmetic and will happily rank 8 above 9; a deterministic score is
reproducible, auditable, and can be re-tuned without re-running the model.
Ask the model what it is good at, and compute what it is bad at.

Every risk entry must cite a real AC line, so the same phantom-reference check
that catches invented test cases catches invented risk too.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Literal, Optional

from anthropic import Anthropic
from pydantic import BaseModel, Field

from src.response_text import extract_text, strip_code_fence

DEFAULT_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-6")

# --------------------------------------------------------------------------
# Scoring. Deliberately in code, not in the prompt.
# --------------------------------------------------------------------------

IMPACT_WEIGHT = {"critical": 8, "high": 5, "medium": 3, "low": 1}
LIKELIHOOD_WEIGHT = {"high": 3, "medium": 2, "low": 1}

# A failure nobody notices is worse than one that pages you at 3am. Silent
# wrong data reaches reports, invoices and downstream systems before anyone
# looks. This multiplier is the single most opinionated number in the file,
# and it is here - visible and tunable - rather than buried in a prompt.
SILENT_FAILURE_MULTIPLIER = 1.5

TEST_LEVELS = (
    "static",        # a type, a lint rule or a review catches it; no test needed
    "unit",          # pure logic, no I/O
    "component",     # one module against a real database or real collaborator
    "contract",      # the API's shape and compatibility promise
    "integration",   # the service with its real dependencies
    "e2e",           # through the whole stack, usually a browser
    "exploratory",   # a human looking, not worth automating
)

SKIP_REASONS = (
    "covered_by_lower_level",
    "duplicate",
    "out_of_scope",
    "not_cost_effective",
)


class RiskAssessment(BaseModel):
    """One acceptance criterion, judged."""

    model_config = {"extra": "forbid"}

    ac_ref: str = Field(description="The AC line this judges, e.g. 'AC4'.")
    quoted_criterion: str = Field(description="The AC text, quoted, so the judgement is checkable.")
    impact: Literal["critical", "high", "medium", "low"]
    impact_rationale: str
    likelihood: Literal["high", "medium", "low"]
    likelihood_rationale: str
    failure_mode: Literal["silent", "loud"] = Field(
        description="silent: it produces wrong data with no error. loud: it throws, 500s or visibly breaks."
    )
    failure_mode_rationale: str

    def score(self) -> float:
        base = IMPACT_WEIGHT[self.impact] * LIKELIHOOD_WEIGHT[self.likelihood]
        if self.failure_mode == "silent":
            base *= SILENT_FAILURE_MULTIPLIER
        return round(base, 1)


class Placement(BaseModel):
    """Where a test belongs, and whether it earns automation."""

    model_config = {"extra": "forbid"}

    tc_id: str = Field(default="", description="The generated case this places, if there is one.")
    what_it_checks: str
    level: Literal[TEST_LEVELS]  # type: ignore[valid-type]
    level_rationale: str = Field(description="Why this is the CHEAPEST level that can detect the failure.")
    automate: bool
    ac_ref: str = ""


class BlastRadiusQuestion(BaseModel):
    """Something the ticket does not answer and somebody must."""

    model_config = {"extra": "forbid"}

    question: str
    why_it_matters: str
    ask_who: str = Field(default="", description="e.g. 'the API owner', 'the team that owns the mobile client'.")


class DoNotWrite(BaseModel):
    """A test that looks worth writing and is not."""

    model_config = {"extra": "forbid"}

    description: str
    reason: Literal[SKIP_REASONS]  # type: ignore[valid-type]
    covered_by: str = Field(description="What covers it instead, or why nothing needs to.")


class TestStrategy(BaseModel):
    model_config = {"extra": "forbid"}

    ticket_summary: str
    risks: list[RiskAssessment]
    placements: list[Placement] = Field(default_factory=list)
    blast_radius: list[BlastRadiusQuestion] = Field(default_factory=list)
    do_not_write: list[DoNotWrite] = Field(default_factory=list)
    exit_criteria: list[str] = Field(default_factory=list)

    def ranked_risks(self) -> list[tuple[RiskAssessment, float, int]]:
        """Risks sorted by computed score, highest first, with 1-based rank.

        Ties keep the AC's own order, so the output is stable between runs.
        """
        indexed = list(enumerate(self.risks))
        ordered = sorted(indexed, key=lambda pair: (-pair[1].score(), pair[0]))
        return [(risk, risk.score(), rank) for rank, (_, risk) in enumerate(ordered, 1)]

    def automation_split(self) -> dict:
        counts: dict = {"automate": 0, "do_not_automate": 0, "by_level": {}}
        for placement in self.placements:
            counts["automate" if placement.automate else "do_not_automate"] += 1
            counts["by_level"][placement.level] = counts["by_level"].get(placement.level, 0) + 1
        return counts


SYSTEM_PROMPT = """\
You are a senior QA engineer writing the test strategy for one ticket. You are
NOT writing test cases. Someone else already did that, or will.

A strategy answers what an exhaustive case list cannot: what matters most, where
each check belongs, what else this change touches, and what to deliberately not
test.

Return ONLY a JSON object. No markdown, no code fence, no commentary.

{
  "ticket_summary": "One sentence: what changes, in plain words.",
  "risks": [
    {
      "ac_ref": "AC1",
      "quoted_criterion": "the AC text, quoted exactly",
      "impact": "critical|high|medium|low",
      "impact_rationale": "What goes wrong in production if this is broken. Be concrete.",
      "likelihood": "high|medium|low",
      "likelihood_rationale": "Why this is or is not likely to be got wrong.",
      "failure_mode": "silent|loud",
      "failure_mode_rationale": "Would a failure throw, or quietly return wrong data?"
    }
  ],
  "placements": [
    {
      "tc_id": "TC01 or empty",
      "what_it_checks": "The behaviour, in one line.",
      "level": "static|unit|component|contract|integration|e2e|exploratory",
      "level_rationale": "Why this is the CHEAPEST level that can still detect the failure.",
      "automate": true,
      "ac_ref": "AC1"
    }
  ],
  "blast_radius": [
    {
      "question": "A question the ticket does not answer.",
      "why_it_matters": "What breaks if the answer is bad.",
      "ask_who": "Who can answer it."
    }
  ],
  "do_not_write": [
    {
      "description": "A test that looks worth writing.",
      "reason": "covered_by_lower_level|duplicate|out_of_scope|not_cost_effective",
      "covered_by": "What covers it instead."
    }
  ],
  "exit_criteria": ["Checkable statements that mean testing this feature is done."]
}

RULES

1. One risk entry per acceptance criterion. Every one. Use the AC numbers given
   to you and NEVER invent one: if you cite AC8 and the ticket has seven
   criteria, the strategy is wrong and will be rejected.

2. Quote the criterion you are judging. A judgement you cannot attach to quoted
   text is an opinion about an imaginary requirement.

3. Do NOT score, rank or total anything. No numbers, no "high priority",
   no ordering by importance. Supply the three judgements and stop. Ranking is
   computed from them deterministically, outside your output.

4. failure_mode is the question most test plans miss. A 500 gets noticed in
   minutes. Silently returning the wrong rows reaches a report, an invoice or
   another team's database first. Ask: if this breaks, does anything complain?

5. Placement: choose the cheapest level that can ACTUALLY detect the failure.
   A deduplication rule is a unit or component test, not a browser test, even
   though a browser test would also catch it. Routing everything to e2e is the
   most common and most expensive mistake in test planning. Say what makes the
   level you chose sufficient.

6. automate: false is a legitimate and often correct answer. One-off migration
   checks, anything needing human judgement, and anything that will be deleted
   next quarter should not be automated. Say so.

7. blast_radius is QUESTIONS, not assertions. You can read the ticket; you
   cannot read the codebase, the other consumers, or the release plan. Asking
   "which other clients call this endpoint, and do any of them pass a single
   status today?" is senior. Claiming to know the answer is invention.

8. do_not_write must name what covers the thing instead. "Not needed" without
   a reason is not a decision.

9. If a criterion is ambiguous or self-contradictory, say so in the rationale
   and set likelihood high. Ambiguity is where defects are made.

10. Say less, with more substance. Six sharp risks beat twenty padded ones.
"""


def _build_user_prompt(ac_text: str, suite: Optional[dict]) -> str:
    parts = [
        "Write the test strategy for this ticket.",
        "",
        "---TICKET---",
        ac_text.strip(),
        "---END TICKET---",
    ]
    if suite and suite.get("test_cases"):
        trimmed = [
            {
                "tc_id": tc.get("tc_id", ""),
                "name": tc.get("name", ""),
                "layer": tc.get("layer", ""),
                "ac_ref": tc.get("ac_ref", ""),
            }
            for tc in suite["test_cases"]
        ]
        parts += [
            "",
            "These test cases already exist for this ticket. Place each one, and",
            "say which should not be written at all.",
            "",
            "---EXISTING CASES---",
            json.dumps(trimmed, indent=2),
            "---END CASES---",
        ]
    else:
        parts += [
            "",
            "No test cases exist yet. In `placements`, leave tc_id empty and place",
            "the behaviours the criteria imply.",
        ]
    return "\n".join(parts)


def generate_strategy(
    ac_text: str,
    suite: Optional[dict] = None,
    model: Optional[str] = None,
) -> dict:
    """Generate a test strategy for a ticket. Returns the raw dict."""
    chosen_model = model or DEFAULT_MODEL

    client = Anthropic()
    with client.messages.stream(
        model=chosen_model,
        max_tokens=16000,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": _build_user_prompt(ac_text, suite)}],
    ) as stream:
        response = stream.get_final_message()

    raw_text = strip_code_fence(extract_text(response))
    try:
        return json.loads(raw_text)
    except json.JSONDecodeError as e:
        raise RuntimeError(
            f"The model did not return valid JSON. Error: {e}\n\nRaw output:\n{raw_text[:2000]}"
        )


# --------------------------------------------------------------------------
# CLI: generate a strategy and check it, in one command.
#
#   python -m src.strategy --golden real_fineract_client_status_filter
#   python -m src.strategy ticket.txt --suite suite.json --out strategy.json
#
# Costs one model call. The checks that follow it are free.
# --------------------------------------------------------------------------

def _main() -> int:
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(
        description="Generate a test strategy for a ticket and check it.",
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("ac_file", nargs="?", type=Path,
                        help="File holding the numbered acceptance criteria.")
    source.add_argument("--golden", help="A golden case id from evals/golden/ to use instead.")
    parser.add_argument("--suite", type=Path, default=None,
                        help="A generated suite, so each case is placed at a level.")
    parser.add_argument("--model", default=None, help=f"Default: {DEFAULT_MODEL}")
    parser.add_argument("--out", type=Path, default=None, help="Where to write the strategy JSON.")
    args = parser.parse_args()

    # Imported here so the module itself stays free of eval-harness dependencies.
    from evals.strategy_checks import check_strategy
    from evals.validate_strategy import render

    if args.golden:
        golden_path = Path(__file__).parent.parent / "evals" / "golden" / f"{args.golden}.json"
        if not golden_path.exists():
            available = sorted(p.stem for p in golden_path.parent.glob("*.json"))
            print(f"No golden case '{args.golden}'. Available:", file=sys.stderr)
            for name in available:
                print(f"  {name}", file=sys.stderr)
            return 2
        ac_text = json.loads(golden_path.read_text(encoding="utf-8"))["acceptance_criteria"]
    else:
        ac_text = args.ac_file.read_text(encoding="utf-8")

    suite = None
    suite_ids = None
    if args.suite:
        data = json.loads(args.suite.read_text(encoding="utf-8"))
        suite = data if isinstance(data, dict) else {"test_cases": data}
        suite_ids = {tc.get("tc_id", "") for tc in suite.get("test_cases", []) if tc.get("tc_id")}

    print(f"Generating a strategy with {args.model or DEFAULT_MODEL}...", file=sys.stderr)
    raw = generate_strategy(ac_text, suite=suite, model=args.model)

    out_path = args.out or Path("strategy.json")
    out_path.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {out_path}\n", file=sys.stderr)

    strategy = TestStrategy.model_validate(raw)
    report = check_strategy(strategy, ac_text, suite_ids)
    print(render(strategy, report))
    return 0 if report.is_clean() else 1


if __name__ == "__main__":
    raise SystemExit(_main())
