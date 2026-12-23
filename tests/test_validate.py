"""Offline tests for the one-suite validator."""

import json

from evals.schemas import TestSuite
from evals.validate import build_report, is_clean, load_suite, render
from tests.conftest import make_case

AC = "AC1: first rule\nAC2: second rule\nAC3: third rule"


def suite_of(cases):
    return TestSuite.from_result({"test_cases": cases})


def v2_case(tc_id, layer, tier, ac_ref):
    case = make_case(tc_id, layer=layer, name=f"{tc_id} - {layer} case", ac_ref=ac_ref)
    case["tier"] = tier
    return case


CLEAN_V2 = [
    v2_case("TC01", "Render", "Frontend", "AC1"),
    v2_case("TC02", "Input", "Frontend", "AC2"),
    v2_case("TC03", "ServerValidation", "Backend", "AC3"),
]


def test_clean_suite_is_clean_when_all_layers_required_are_present():
    report = build_report(suite_of(CLEAN_V2), AC, "v2", ["Render", "Input", "ServerValidation"])
    assert report["structural_issues"] == []
    assert report["ac_coverage"]["pct"] == 100.0
    assert is_clean(report)


def test_tier_counts_split_frontend_from_backend():
    report = build_report(suite_of(CLEAN_V2), AC, "v2", [])
    assert report["tier_counts"]["Frontend"] == 2
    assert report["tier_counts"]["Backend"] == 1


def test_uncovered_ac_makes_the_suite_not_clean():
    report = build_report(suite_of(CLEAN_V2[:1]), AC, "v2", [])
    assert report["ac_coverage"]["uncovered"] == ["AC2", "AC3"]
    assert not is_clean(report)


def test_phantom_ref_makes_the_suite_not_clean():
    cases = CLEAN_V2 + [v2_case("TC04", "Contract", "Backend", "AC9")]
    report = build_report(suite_of(cases), AC, "v2", [])
    assert report["ac_coverage"]["phantom_refs"] == {"TC04": ["AC9"]}
    assert not is_clean(report)


def test_unnumbered_ac_reports_unknown_rather_than_zero():
    """An unnumbered ticket is a traceability problem, not a coverage failure."""
    report = build_report(suite_of(CLEAN_V2), "The email must be valid.", "v2", [])
    assert report["ac_numbered"] is False
    assert report["ac_coverage"] is None
    assert "UNKNOWN" in render(report)
    assert not is_clean(report)


def test_render_mentions_the_mislabelled_tier():
    cases = [v2_case("TC01", "ServerValidation", "Frontend", "AC1")]
    report = build_report(suite_of(cases), AC, "v2", [])
    assert "does not match layer" in render(report)


def test_load_suite_accepts_a_bare_list(tmp_path):
    path = tmp_path / "suite.json"
    path.write_text(json.dumps([make_case("TC01", name="TC01 - A")]), encoding="utf-8")
    assert "test_cases" in load_suite(str(path))


def test_load_suite_accepts_the_wrapped_object(tmp_path):
    path = tmp_path / "suite.json"
    path.write_text(json.dumps({"test_cases": [make_case("TC01", name="TC01 - A")]}), encoding="utf-8")
    assert len(load_suite(str(path))["test_cases"]) == 1


def test_v1_suite_validates_under_v1_without_tiers():
    cases = [
        make_case("TC01", layer="UI", name="TC01 - A", ac_ref="AC1"),
        make_case("TC02", layer="Field", name="TC02 - B", ac_ref="AC2"),
        make_case("TC03", layer="Integration", name="TC03 - C", ac_ref="AC3"),
    ]
    report = build_report(suite_of(cases), AC, "v1", ["UI", "Field", "Integration"])
    assert report["structural_issues"] == []
    assert is_clean(report)
