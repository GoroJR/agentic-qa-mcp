"""Guards for the price table. The bug these exist for: PRICES was declared as
an empty dict in run_evals and never filled, so every cost it reported was
None and nobody noticed, because None renders as nothing."""

import pytest

from evals.pricing import PRICES, price_for
from evals.run_evals import PRICES as RUNNER_PRICES
from evals.run_evals import cost_usd


class Usage:
    def __init__(self, inp, out):
        self.input_tokens = inp
        self.output_tokens = out


def test_the_table_is_not_empty():
    """The original defect, stated as a test. An empty table makes every
    downstream cost None, which looks like 'free' rather than 'unknown'."""
    assert PRICES, "an empty price table silently disables all cost reporting"
    assert len(PRICES) >= 5


def test_the_runner_and_the_estimator_share_one_table():
    """Two tables is how they start disagreeing."""
    assert RUNNER_PRICES is PRICES


def test_the_runner_can_now_price_the_default_model():
    from src.test_generator import DEFAULT_MODEL

    assert price_for(DEFAULT_MODEL) is not None, (
        f"{DEFAULT_MODEL} is the model the project actually runs; "
        "if it is unpriced, every report says None"
    )


def test_cost_is_computed_from_input_and_output_separately():
    # 1500 in at $2/MTok = $0.003; 6000 out at $10/MTok = $0.060
    assert cost_usd("claude-sonnet-5-6", Usage(1500, 6000)) == pytest.approx(0.063)


def test_output_is_dearer_than_input_for_every_model():
    for model, (price_in, price_out) in PRICES.items():
        assert price_out > price_in, f"{model} has output priced at or below input"


def test_an_unknown_model_returns_none_rather_than_a_wrong_number():
    """Silently falling back to a cheaper model's rate would understate the
    bill, which is the one direction that matters."""
    assert price_for("claude-not-a-real-model") is None
    assert cost_usd("claude-not-a-real-model", Usage(1000, 1000)) is None


def test_no_usage_means_no_cost():
    assert cost_usd("claude-sonnet-5-6", None) is None
