"""
LLM-as-judge for a generated 9-layer suite.

The deterministic checks prove a suite is well-formed. They cannot prove it is
*good* - that the steps would really exercise the behaviour, that the expected
results match the AC, that a case filed under "Integration" is actually an
integration test. That is what the judge is for.

It answers two questions per golden case:
  1. Coverage - was each expected scenario genuinely tested?
  2. Rubric   - how good is the suite on four axes, 1 to 5?

Costs money and needs ANTHROPIC_API_KEY, so it is opt-in: the CI job runs the
deterministic checks only.
"""

import json
from typing import List, Optional

from anthropic import Anthropic, APIError
from pydantic import BaseModel, Field, ValidationError

from evals.schemas import TestSuite

JUDGE_MODEL = "claude-opus-5-6"

JUDGE_SYSTEM = """You are a strict QA lead reviewing a test suite written by someone else.

You receive acceptance criteria, a list of expected scenarios (the golden set),
and a generated test suite built on a 9-layer framework
(UI, Field, Conditional, Combination, Action, Persistence, Integration,
Accessibility, Ambiguity).

Do two things:

1. Coverage: for EVERY expected scenario, decide whether at least one generated
   test case genuinely tests it. "Genuinely" means the steps would actually
   exercise that behaviour and the expected result would detect a failure.
   A case that only mentions the topic in its title or description does not
   count. List the tc_ids of the matching cases.

2. Rubric: score the whole suite from 1 (poor) to 5 (excellent) on:
   - specificity: steps are concrete and executable, with real example values,
     not "enter invalid data" or "verify it works"
   - correctness: expected results match the acceptance criteria exactly
   - non_duplication: cases test different things; no padding, no the-same-test-
     three-times
   - layer_fidelity: each case is filed under the layer it actually belongs to
     (a backend payload assertion is Integration, not UI)
   Then list concrete issues: wrong expectations, missing boundaries, vague
   steps, cases in the wrong layer, ambiguity that was guessed at instead of
   flagged.

Be strict and evidence-based. Do not reward volume: a 60-case suite that pads
three layers is worse than a 30-case suite that covers the AC."""


class ScenarioVerdict(BaseModel):
    scenario_id: str
    covered: bool
    matched_case_ids: List[str]
    note: str


class RubricScores(BaseModel):
    specificity: int = Field(ge=1, le=5)
    correctness: int = Field(ge=1, le=5)
    non_duplication: int = Field(ge=1, le=5)
    layer_fidelity: int = Field(ge=1, le=5)

    def mean(self) -> float:
        return (
            self.specificity + self.correctness + self.non_duplication + self.layer_fidelity
        ) / 4


class JudgeResult(BaseModel):
    coverage: List[ScenarioVerdict]
    rubric: RubricScores
    issues: List[str]


class JudgeError(Exception):
    """Raised when the judge does not return a usable verdict."""


def judge_suite(
    golden: dict,
    suite: TestSuite,
    client: Optional[Anthropic] = None,
    model: str = JUDGE_MODEL,
):
    """Return (JudgeResult, usage) for one golden case."""
    client = client or Anthropic()
    prompt = (
        f"<acceptance_criteria>\n{golden['acceptance_criteria']}\n</acceptance_criteria>\n\n"
        f"<expected_scenarios>\n{json.dumps(golden['expected_scenarios'], indent=2)}\n"
        f"</expected_scenarios>\n\n"
        f"<generated_suite>\n{json.dumps(suite.model_dump(), indent=2)}\n</generated_suite>"
    )

    try:
        response = client.messages.parse(
            model=model,
            max_tokens=16000,
            system=JUDGE_SYSTEM,
            messages=[{"role": "user", "content": prompt}],
            output_format=JudgeResult,
        )
    except ValidationError as e:
        raise JudgeError(f"Response did not match the schema: {e.error_count()} error(s).") from e
    except APIError as e:
        raise JudgeError(f"API error: {e}") from e

    if response.stop_reason == "refusal":
        raise JudgeError("Judge model refused the request.")
    if response.stop_reason == "max_tokens":
        raise JudgeError("Judge response hit max_tokens.")
    if response.stop_reason == "schema_enforcement_failed":
        # Current models return this (HTTP 200) when output never matched the
        # schema. Discard it; a retry often succeeds.
        raise JudgeError("Judge output did not satisfy the schema; retry.")
    if response.parsed_output is None:
        raise JudgeError("Judge response could not be parsed.")

    return response.parsed_output, response.usage


def scenario_coverage(golden: dict, suite: TestSuite, verdict: JudgeResult) -> dict:
    """Score scenario coverage against the golden ids, not whatever the judge returned.

    A scenario counts as covered only if the judge said so AND cited at least one
    tc_id that really exists in the suite. A missing verdict counts as not
    covered - the judge forgetting a scenario is not evidence of coverage.
    """
    real_ids = {case.tc_id for case in suite.test_cases}
    expected_ids = [s["id"] for s in golden["expected_scenarios"]]
    by_id = {v.scenario_id: v for v in verdict.coverage}

    covered, uncovered, hallucinated = [], [], {}
    for scenario_id in expected_ids:
        v = by_id.get(scenario_id)
        if v is None:
            uncovered.append(scenario_id)
            continue
        cited_real = [cid for cid in v.matched_case_ids if cid in real_ids]
        cited_fake = [cid for cid in v.matched_case_ids if cid not in real_ids]
        if cited_fake:
            hallucinated[scenario_id] = cited_fake
        if v.covered and cited_real:
            covered.append(scenario_id)
        else:
            uncovered.append(scenario_id)

    return {
        "pct": round(100.0 * len(covered) / len(expected_ids), 1) if expected_ids else 0.0,
        "covered": covered,
        "uncovered": uncovered,
        "judge_cited_missing_ids": hallucinated,
    }
