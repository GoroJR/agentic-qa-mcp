"""Tests for the three-way comparison. The matcher decides what counts as the
same behaviour, so its banding and its one-to-one guarantee are what matter."""

import pytest

from evals.compare_to_ground_truth import (
    MATCH_CONFIDENT,
    MATCH_LIKELY,
    case_text,
    compare,
    overlap,
    tokens,
)

GOLDEN = {
    "id": "demo",
    "source": "Hand written.",
    "acceptance_criteria": (
        "AC1: Users can change a survey's status from the context menu\n"
        "AC2: Read-only users cannot change survey status\n"
        "AC3: A success toast is shown after the update succeeds\n"
    ),
    "real_placement": {"unit": 2},
    "expected_scenarios": [
        {"id": "S1", "description": "rolls back to previous cache data when the mutation fails",
         "level": "unit", "ac_ref": "AC1"},
        {"id": "S2", "description": "passes the correct surveyId and status to the client function",
         "level": "unit", "ac_ref": "AC1"},
    ],
}


# ------------------------------------------------------------------ tokens

def test_camelcase_is_split_so_real_test_names_can_match_prose():
    assert "rejects" in tokens("rejectsDifferentCurrency")
    assert "currency" in tokens("rejectsDifferentCurrency")


def test_stopwords_and_qa_filler_are_dropped():
    """'Verify that the user should be able to' is noise in every suite and
    would otherwise match everything to everything."""
    assert tokens("Verify that the user should be able to") == set()


# ------------------------------------------------------------------ overlap

def test_the_same_behaviour_in_different_words_scores_confident():
    score = overlap(
        "Verify a read-only user cannot change the survey status",
        "gatesStatusChangeForReadOnlyRole",
    )
    assert score >= MATCH_CONFIDENT, score


def test_unrelated_behaviour_scores_below_the_floor():
    assert overlap("Verify the success toast appears",
                   "flattens every fetched page") < MATCH_LIKELY


def test_overlap_is_not_jaccard():
    """A terse real name and a verbose generated case describing the same thing
    must score high; Jaccard would punish the length gap instead of the meaning."""
    terse = "rejectsDifferentCurrency"
    verbose = ("Given a savings account in a different currency from the charge, "
               "when the user submits the payment, the request is rejected")
    assert overlap(verbose, terse) >= MATCH_CONFIDENT


def test_empty_text_scores_zero_rather_than_dividing_by_zero():
    assert overlap("", "anything") == 0.0


# ------------------------------------------------------------------ case_text

@pytest.mark.parametrize("case,expected", [
    ({"description": "d"}, "d"),
    ({"title": "t"}, "t"),
    ({"scenario": "s"}, "s"),
    ({"tc_id": "TC01"}, ""),
])
def test_case_text_handles_however_the_suite_spells_it(case, expected):
    assert case_text(case) == expected


# ------------------------------------------------------------------ the lists

def test_no_suite_reports_the_baseline_only():
    result = compare(GOLDEN, None)
    assert result.suite_given is False
    assert result.both == [] and result.team_only == []
    assert result.ac_total == ["AC1", "AC2", "AC3"]
    assert result.ac_covered_by_team == {"AC1"}, "only AC1 has a landed test"


def test_the_three_lists_are_disjoint_and_complete():
    suite = {"test_cases": [
        {"tc_id": "TC01", "description": "rolls back to the previous cache data when the mutation fails"},
        {"tc_id": "TC02", "description": "shows a success toast after the status update succeeds"},
    ]}
    result = compare(GOLDEN, suite)

    matched_gen = [m.gen_id for m in result.both + result.uncertain]
    matched_exp = [m.exp_id for m in result.both + result.uncertain]

    assert not set(matched_exp) & {sid for sid, _ in result.team_only}
    assert not set(matched_gen) & {tid for tid, _ in result.generator_only}
    # Every scenario and every case lands in exactly one list.
    assert len(matched_exp) + len(result.team_only) == len(GOLDEN["expected_scenarios"])
    assert len(matched_gen) + len(result.generator_only) == len(suite["test_cases"])


def test_a_real_test_is_never_credited_to_two_generated_cases():
    """Three near-identical generated cases must not all claim S1 - otherwise
    padding the suite would inflate the BOTH list for free."""
    suite = {"test_cases": [
        {"tc_id": f"TC0{i}", "description": "rolls back to previous cache data when the mutation fails"}
        for i in (1, 2, 3)
    ]}
    result = compare(GOLDEN, suite)
    claimed = [m.exp_id for m in result.both + result.uncertain]
    assert claimed.count("S1") <= 1
    assert len(result.generator_only) >= 2


def test_a_scenario_the_generator_missed_appears_in_team_only():
    suite = {"test_cases": [{"tc_id": "TC01", "description": "something entirely unrelated to caching"}]}
    result = compare(GOLDEN, suite)
    assert {sid for sid, _ in result.team_only} == {"S1", "S2"}
    assert result.generator_only[0][0] == "TC01"


def test_generated_placement_is_tallied_for_the_comparison():
    suite = {"test_cases": [
        {"tc_id": "TC01", "description": "x", "level": "e2e"},
        {"tc_id": "TC02", "description": "y", "level": "e2e"},
        {"tc_id": "TC03", "description": "z", "level": "unit"},
    ]}
    result = compare(GOLDEN, suite)
    assert result.generated_placement == {"e2e": 2, "unit": 1}
    assert result.real_placement == {"unit": 2}


def test_pipeline_provenance_is_surfaced_in_the_result():
    golden = dict(GOLDEN, source="Generated by /ship-ticket. Curated by the pipeline.")
    assert "survives review" in compare(golden, None).provenance_note


def test_handwritten_provenance_adds_no_note():
    assert compare(GOLDEN, None).provenance_note == ""


# ------------------------------------------------------- reading an evals report

def write_report(tmp_path, runs):
    import json as _json
    path = tmp_path / "evals-20261223-120000.json"
    path.write_text(_json.dumps({"generated_at": "x", "runs": runs}), encoding="utf-8")
    return path


def test_a_suite_is_read_out_of_an_evals_report(tmp_path):
    """run_evals writes a REPORT, not a bare suite, and the run is keyed on
    case_id - verified against run_one rather than guessed."""
    from evals.compare_to_ground_truth import suite_from_report

    path = write_report(tmp_path, [
        {"case_id": "demo", "framework": "v1",
         "test_cases": [{"tc_id": "TC01", "description": "a"}]},
        {"case_id": "demo", "framework": "v2",
         "test_cases": [{"tc_id": "TC02", "description": "b"}, {"tc_id": "TC03", "description": "c"}]},
    ])

    v2 = suite_from_report(str(path), "demo", "v2")
    assert [c["tc_id"] for c in v2["test_cases"]] == ["TC02", "TC03"]

    v1 = suite_from_report(str(path), "demo", "v1")
    assert [c["tc_id"] for c in v1["test_cases"]] == ["TC01"]


def test_an_unknown_case_lists_what_the_report_does_hold(tmp_path, capsys):
    from evals.compare_to_ground_truth import suite_from_report

    path = write_report(tmp_path, [{"case_id": "other", "framework": "v1", "test_cases": [{}]}])
    assert suite_from_report(str(path), "demo", None) is None
    assert "other" in capsys.readouterr().err


def test_a_failed_run_is_reported_rather_than_compared_as_empty(tmp_path, capsys):
    from evals.compare_to_ground_truth import suite_from_report

    path = write_report(tmp_path, [
        {"case_id": "demo", "framework": "v1", "error": "generation failed: TimeoutError"},
    ])
    assert suite_from_report(str(path), "demo", None) is None
    assert "generation failed" in capsys.readouterr().err


def test_an_old_report_without_test_cases_says_to_re_run(tmp_path, capsys):
    """Reports written before suites were retained must not silently compare
    as an empty suite - that would read as 'the generator found nothing'."""
    from evals.compare_to_ground_truth import suite_from_report

    path = write_report(tmp_path, [{"case_id": "demo", "framework": "v1", "total_cases": 12}])
    assert suite_from_report(str(path), "demo", None) is None
    assert "re-run" in capsys.readouterr().err


def test_a_missing_framework_names_the_ones_present(tmp_path, capsys):
    from evals.compare_to_ground_truth import suite_from_report

    path = write_report(tmp_path, [
        {"case_id": "demo", "framework": "v1", "test_cases": [{"tc_id": "TC01", "description": "a"}]},
    ])
    assert suite_from_report(str(path), "demo", "v2") is None
    assert "v1" in capsys.readouterr().err
