"""Offline tests for judge post-processing (no API call involved)."""

from evals.judge import JudgeResult, RubricScores, ScenarioVerdict, scenario_coverage
from tests.conftest import make_case, make_suite

GOLDEN = {
    "acceptance_criteria": "AC1: a\nAC2: b",
    "expected_scenarios": [
        {"id": "S1", "description": "first"},
        {"id": "S2", "description": "second"},
        {"id": "S3", "description": "third"},
    ],
}

SUITE = make_suite([
    make_case("TC01", name="TC01 - One"),
    make_case("TC02", name="TC02 - Two"),
])


def verdict(coverage, rubric=(4, 4, 4, 4), issues=()):
    return JudgeResult(
        coverage=coverage,
        rubric=RubricScores(
            specificity=rubric[0],
            correctness=rubric[1],
            non_duplication=rubric[2],
            layer_fidelity=rubric[3],
        ),
        issues=list(issues),
    )


def v(scenario_id, covered, ids, note="n"):
    return ScenarioVerdict(scenario_id=scenario_id, covered=covered, matched_case_ids=ids, note=note)


def test_covered_scenario_needs_a_real_case_id():
    result = scenario_coverage(GOLDEN, SUITE, verdict([
        v("S1", True, ["TC01"]),
        v("S2", False, []),
        v("S3", True, ["TC02"]),
    ]))
    assert result["covered"] == ["S1", "S3"]
    assert result["uncovered"] == ["S2"]


def test_covered_true_with_only_invented_ids_does_not_count():
    result = scenario_coverage(GOLDEN, SUITE, verdict([
        v("S1", True, ["TC99"]),
        v("S2", True, ["TC02"]),
        v("S3", False, []),
    ]))
    assert result["covered"] == ["S2"]
    assert "S1" in result["uncovered"]
    assert result["judge_cited_missing_ids"] == {"S1": ["TC99"]}


def test_scenario_the_judge_forgot_counts_as_uncovered():
    result = scenario_coverage(GOLDEN, SUITE, verdict([v("S1", True, ["TC01"])]))
    assert result["uncovered"] == ["S2", "S3"]
    assert result["pct"] == 33.3


def test_rubric_mean_is_averaged_over_four_axes():
    assert RubricScores(specificity=5, correctness=4, non_duplication=3, layer_fidelity=4).mean() == 4.0
