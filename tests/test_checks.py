"""Offline tests for the deterministic structural checks."""

from evals.checks import missing_layers, structural_issues
from tests.conftest import make_case, make_suite


def test_clean_suite_has_no_issues(clean_suite):
    assert structural_issues(clean_suite) == []


def test_empty_suite_is_reported():
    assert structural_issues(make_suite([])) == ["suite contains no test cases"]


def test_bad_tc_id_format_is_reported():
    issues = structural_issues(make_suite([make_case("TC1", name="TC1 - Short id")]))
    assert any("tc_id does not match" in i for i in issues)


def test_unknown_layer_is_reported():
    issues = structural_issues(make_suite([make_case(layer="Performance")]))
    assert any("unknown layer 'Performance'" in i for i in issues)


def test_name_must_be_prefixed_with_tc_id():
    issues = structural_issues(make_suite([make_case("TC01", name="Booking page renders")]))
    assert any("must start with 'TC01 - '" in i for i in issues)


def test_single_step_case_is_reported():
    issues = structural_issues(make_suite([make_case(steps="1. Click save")]))
    assert any("only 1 step(s)" in i for i in issues)


def test_unnumbered_steps_are_reported():
    issues = structural_issues(make_suite([make_case(steps="Click save then look at the page")]))
    assert any("not numbered" in i for i in issues)


def test_missing_expected_is_reported():
    issues = structural_issues(make_suite([make_case(expected="   ")]))
    assert any("missing expected result" in i for i in issues)


def test_bad_priority_is_reported():
    issues = structural_issues(make_suite([make_case(priority="Critical")]))
    assert any("priority 'Critical'" in i for i in issues)


def test_missing_ac_ref_is_reported():
    issues = structural_issues(make_suite([make_case(ac_ref="")]))
    assert any("missing ac_ref" in i for i in issues)


def test_ambiguity_case_without_comments_is_reported():
    issues = structural_issues(make_suite([make_case(layer="Ambiguity", comments="")]))
    assert any("must explain the ambiguity" in i for i in issues)


def test_mockup_derived_case_without_comments_is_reported():
    issues = structural_issues(make_suite([make_case(ac_ref="Mockup-derived", comments="")]))
    assert any("must say in comments what the mockup showed" in i for i in issues)


def test_duplicate_ids_and_names_are_reported():
    issues = structural_issues(make_suite([
        make_case("TC01", name="TC01 - Same thing"),
        make_case("TC01", name="TC01 - Same thing"),
    ]))
    assert any("duplicate tc_id" in i for i in issues)
    assert any("duplicate name" in i for i in issues)


def test_gap_in_sequence_is_reported():
    issues = structural_issues(make_suite([
        make_case("TC01", name="TC01 - First"),
        make_case("TC03", name="TC03 - Third"),
    ]))
    assert any("sequence is not TC01..TC02" in i and "TC02" in i for i in issues)


def test_missing_layers_lists_only_absent_ones(clean_suite):
    assert missing_layers(clean_suite, ["UI", "Field", "Integration"]) == ["Integration"]
