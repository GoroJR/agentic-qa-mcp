"""Shared fixtures: small, hand-built suites so the offline tests need no API."""

import pytest

from evals.schemas import TestSuite


def make_case(
    tc_id="TC01",
    layer="UI",
    name=None,
    steps="1. Open the page\n2. Observe the header",
    expected="The header is visible",
    priority="High",
    ac_ref="AC1",
    comments="",
    description="Verifies the header renders.",
):
    return {
        "tc_id": tc_id,
        "layer": layer,
        "name": name if name is not None else f"{tc_id} - Example case",
        "description": description,
        "steps": steps,
        "expected": expected,
        "priority": priority,
        "ac_ref": ac_ref,
        "comments": comments,
    }


def make_suite(cases):
    return TestSuite.from_result({"test_cases": cases})


@pytest.fixture
def clean_suite():
    """A small suite with nothing structurally wrong with it."""
    return make_suite([
        make_case("TC01", "UI", name="TC01 - Booking page renders", ac_ref="AC1"),
        make_case("TC02", "Field", name="TC02 - Email format is validated", ac_ref="AC2"),
        make_case(
            "TC03",
            "Ambiguity",
            name="TC03 - Conflict between AC and mockup on row limit",
            ac_ref="AC2",
            comments="AC2 says max 10 rows; the mockup shows 11. Flagged for the BA.",
        ),
    ])
