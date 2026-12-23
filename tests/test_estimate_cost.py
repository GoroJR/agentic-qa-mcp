"""Tests for the cost estimator. The arithmetic must be right and the
uncertainty must stay visible - an estimate that looks exact is worse than
no estimate."""

import json

import pytest

from evals.estimate_cost import (
    CHARS_PER_TOKEN,
    PRICES,
    THINKING_MULTIPLE,
    Estimate,
    estimate_generation,
    estimate_input,
    money,
)

CASE = {
    "id": "demo",
    "acceptance_criteria": "AC1: one\nAC2: two\nAC3: three\n",
    "min_cases": 10,
    "expected_scenarios": [{"id": f"S{i}", "description": "d"} for i in range(8)],
}


def est(**kw) -> Estimate:
    base = dict(label="l", model="claude-sonnet-5-6", input_tokens=1000,
                input_exact=False, json_low=100, json_mid=200, json_high=400)
    base.update(kw)
    return Estimate(**base)


# ------------------------------------------------------------- arithmetic

def test_thinking_is_added_to_output_not_ignored():
    """The bug this guards: billing only the visible JSON understates the cost
    several times over, because thinking cannot be switched off."""
    low, mid, high = est().output_range()
    assert low == int(100 * (1 + THINKING_MULTIPLE[0]))
    assert mid == int(200 * (1 + THINKING_MULTIPLE[1]))
    assert high == int(400 * (1 + THINKING_MULTIPLE[2]))
    assert mid > 200, "thinking must increase the billed output"


def test_cost_uses_the_input_and_output_rates_separately():
    e = est(input_tokens=1_000_000, json_low=1_000_000, json_mid=1_000_000,
            json_high=1_000_000)
    in_price, out_price = PRICES["claude-sonnet-5-6"]
    low = e.cost_range()[0]
    expected = in_price + (1 + THINKING_MULTIPLE[0]) * out_price
    assert low == pytest.approx(expected, rel=1e-6)


def test_output_is_dearer_than_input_so_the_ordering_holds():
    low, mid, high = est().cost_range()
    assert low < mid < high


def test_an_unknown_model_falls_back_rather_than_crashing():
    """A new model id should not make the estimator unusable; it should price
    it as the common case and keep going."""
    assert est(model="claude-future-9").cost_range()[1] > 0


@pytest.mark.parametrize("model", list(PRICES))
def test_every_priced_model_produces_a_cost(model):
    assert est(model=model).cost_range()[1] > 0


# ------------------------------------------------------------- honesty

def test_without_a_key_the_input_count_is_marked_inexact(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    tokens, exact = estimate_input("claude-sonnet-5-6", "a" * 360, "b" * 360)
    assert exact is False
    assert tokens == pytest.approx(720 / CHARS_PER_TOKEN, rel=0.01)


def test_the_fallback_ratio_is_not_presented_as_precise(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    e = estimate_generation(CASE, "v1", "claude-sonnet-5-6")
    assert e.input_exact is False, "must not claim exactness it does not have"


def test_generation_scales_with_the_number_of_cases_wanted():
    small = estimate_generation(dict(CASE, min_cases=5, expected_scenarios=[]),
                                "v1", "claude-sonnet-5-6")
    large = estimate_generation(dict(CASE, min_cases=50, expected_scenarios=[]),
                                "v1", "claude-sonnet-5-6")
    assert large.json_mid > small.json_mid * 5


def test_the_scenario_count_raises_the_target_above_min_cases():
    """A case wanting 10 but listing 17 real scenarios should be priced for 17."""
    many = dict(CASE, min_cases=10,
                expected_scenarios=[{"id": f"S{i}", "description": "d"} for i in range(17)])
    assert estimate_generation(many, "v1", "claude-sonnet-5-6").json_mid \
        > estimate_generation(dict(CASE, expected_scenarios=[]), "v1", "claude-sonnet-5-6").json_mid


def test_v2_costs_more_input_than_v1_because_its_prompt_is_longer(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    v1 = estimate_generation(CASE, "v1", "claude-sonnet-5-6")
    v2 = estimate_generation(CASE, "v2", "claude-sonnet-5-6")
    assert v2.input_tokens > v1.input_tokens


# ------------------------------------------------------------- formatting

@pytest.mark.parametrize("value,expected", [
    (0.0001, "$0.0001"),
    (0.0066, "$0.0066"),
    (0.133, "$0.133"),
    (12.912, "$12.912"),
])
def test_small_amounts_keep_enough_decimals_to_be_readable(value, expected):
    assert money(value) == expected


def test_real_golden_cases_all_price_without_error(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from evals.estimate_cost import GOLDEN_DIR

    for path in GOLDEN_DIR.glob("*.json"):
        case = json.loads(path.read_text(encoding="utf-8"))
        for framework in ("v1", "v2"):
            assert estimate_generation(case, framework, "claude-sonnet-5-6").cost_range()[1] > 0
