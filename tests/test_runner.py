"""End-to-end test of the scoring pipeline with a stubbed generator (no API)."""

import json

import pytest

from evals import run_evals
from evals.run_evals import aggregate, markdown_table, run_one

GOLDEN = {
    "id": "stub_case",
    "acceptance_criteria": "AC1: first thing\nAC2: second thing\nAC3: third thing",
    "required_layers": ["UI", "Field", "Integration"],
    "min_cases": 2,
    "expected_scenarios": [{"id": "S1", "description": "first"}],
}


def case(tc_id, layer, ac_ref, steps="1. Do a thing\n2. Check the result"):
    return {
        "tc_id": tc_id,
        "layer": layer,
        "name": f"{tc_id} - Case {tc_id}",
        "description": "d",
        "steps": steps,
        "expected": "Something observable happens",
        "priority": "High",
        "ac_ref": ac_ref,
        "comments": "",
    }


GOOD_OUTPUT = {"test_cases": [
    case("TC01", "UI", "AC1"),
    case("TC02", "Field", "AC2"),
    case("TC03", "Integration", "AC3"),
]}


def stub_generator(output):
    def _generate(ac_text, model=None, **kwargs):
        if isinstance(output, Exception):
            raise output
        return output
    return _generate


def test_good_output_scores_cleanly(monkeypatch):
    monkeypatch.setattr(run_evals, "generate_test_cases", stub_generator(GOOD_OUTPUT))
    run = run_one(GOLDEN, None, use_judge=False, judge_model="x")

    assert "error" not in run
    assert run["total_cases"] == 3
    assert run["meets_min_cases"] is True
    assert run["structural_issues"] == []
    assert run["missing_layers"] == []
    assert run["ac_coverage"]["pct"] == 100.0


def test_partial_coverage_and_missing_layer_are_reported(monkeypatch):
    output = {"test_cases": [case("TC01", "UI", "AC1"), case("TC02", "UI", "AC1")]}
    monkeypatch.setattr(run_evals, "generate_test_cases", stub_generator(output))
    run = run_one(GOLDEN, None, use_judge=False, judge_model="x")

    assert run["ac_coverage"]["pct"] == pytest.approx(33.3, abs=0.1)
    assert run["ac_coverage"]["uncovered"] == ["AC2", "AC3"]
    assert sorted(run["missing_layers"]) == ["Field", "Integration"]
    assert run["meets_min_cases"] is True


def test_generation_failure_is_recorded_not_raised(monkeypatch):
    monkeypatch.setattr(run_evals, "generate_test_cases", stub_generator(RuntimeError("bad JSON")))
    run = run_one(GOLDEN, None, use_judge=False, judge_model="x")
    assert run["error"].startswith("generation failed: RuntimeError")


def test_schema_violation_is_recorded_not_raised(monkeypatch):
    bad = {"test_cases": [{"tc_id": "TC01", "layer": "UI", "name": "TC01 - x",
                           "steps": "1. a\n2. b", "expected": "e", "surprise": "field"}]}
    monkeypatch.setattr(run_evals, "generate_test_cases", stub_generator(bad))
    run = run_one(GOLDEN, None, use_judge=False, judge_model="x")
    assert "did not match the suite schema" in run["error"]
    assert run["schema_errors"]


def test_aggregate_reports_spread_across_repeats():
    runs = [
        {"case_id": "c", "total_cases": 10, "structural_issue_count": 0,
         "missing_layers": [], "ac_coverage": {"pct": 100.0, "uncovered": [], "phantom_refs": {}}},
        {"case_id": "c", "total_cases": 8, "structural_issue_count": 2,
         "missing_layers": ["Integration"],
         "ac_coverage": {"pct": 66.7, "uncovered": ["AC3"], "phantom_refs": {"TC02": ["AC9"]}}},
    ]
    row = aggregate(runs)
    assert row["runs"] == 2
    assert row["ac_coverage_mean"] == pytest.approx(83.35, abs=0.05)
    assert row["ac_coverage_min"] == 66.7
    assert row["uncovered_ac"] == ["AC3"]
    assert row["missing_layers"] == ["Integration"]
    assert row["phantom_ref_runs"] == 1


def test_aggregate_handles_all_runs_failing():
    row = aggregate([{"case_id": "c", "error": "generation failed"}])
    assert row["error"] == "generation failed"


def test_markdown_table_renders_rows_and_errors():
    table = markdown_table([
        aggregate([{"case_id": "ok", "total_cases": 5, "structural_issue_count": 0,
                    "missing_layers": [], "ac_coverage": {"pct": 100.0, "uncovered": [], "phantom_refs": {}}}]),
        {"case_id": "broken", "error": "generation failed"},
    ], judged=False)
    assert "| ok |" in table
    assert "broken" in table
