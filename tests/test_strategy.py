"""Tests for the strategy model and its deterministic checks."""

import pytest

from evals.strategy_checks import (
    E2E_SHARE_WARNING,
    ac_lines,
    check_strategy,
    quote_overlap,
)
from src.strategy import (
    IMPACT_WEIGHT,
    SILENT_FAILURE_MULTIPLIER,
    BlastRadiusQuestion,
    DoNotWrite,
    Placement,
    RiskAssessment,
    TestStrategy,
)

AC = """Acceptance Criteria:
AC1: The endpoint returns clients whose status is pending or active.
AC2: Omitting the status parameter preserves the existing unfiltered behavior.
AC3: Repeating a valid status does not duplicate clients.
"""

LONG = "A rationale long enough to actually be a reason rather than a label."


def risk(ref, text, impact="high", likelihood="medium", mode="silent"):
    return RiskAssessment(
        ac_ref=ref, quoted_criterion=text, impact=impact, impact_rationale=LONG,
        likelihood=likelihood, likelihood_rationale=LONG,
        failure_mode=mode, failure_mode_rationale=LONG,
    )


def placement(level="unit", ref="AC1", tc_id=""):
    return Placement(tc_id=tc_id, what_it_checks="something", level=level,
                     level_rationale=LONG, automate=True, ac_ref=ref)


def strategy(risks=None, placements=None, blast=None, skips=None, exits=None):
    lines = ac_lines(AC)
    return TestStrategy(
        ticket_summary="A ticket.",
        risks=risks if risks is not None else [risk(r, lines[r]) for r in ("AC1", "AC2", "AC3")],
        placements=placements if placements is not None else [placement()],
        blast_radius=blast if blast is not None else [
            BlastRadiusQuestion(question="Who else calls this?", why_it_matters=LONG)],
        do_not_write=skips if skips is not None else [
            DoNotWrite(description="a UI test", reason="out_of_scope", covered_by="nothing")],
        exit_criteria=exits if exits is not None else ["All named tests pass."],
    )


# ----------------------------------------------------------------- scoring

def test_score_is_computed_not_supplied():
    """The model never supplies a number; the code derives it."""
    r = risk("AC1", "x", impact="critical", likelihood="high", mode="silent")
    expected = IMPACT_WEIGHT["critical"] * 3 * SILENT_FAILURE_MULTIPLIER
    assert r.score() == pytest.approx(expected)


def test_silent_failures_outrank_loud_ones_at_equal_impact():
    loud = risk("AC1", "x", impact="high", likelihood="high", mode="loud")
    silent = risk("AC2", "x", impact="high", likelihood="high", mode="silent")
    assert silent.score() > loud.score()


def test_ranking_is_highest_first():
    s = strategy(risks=[
        risk("AC1", ac_lines(AC)["AC1"], impact="low", likelihood="low", mode="loud"),
        risk("AC2", ac_lines(AC)["AC2"], impact="critical", likelihood="high", mode="silent"),
    ])
    ranked = s.ranked_risks()
    assert ranked[0][0].ac_ref == "AC2"
    assert ranked[0][2] == 1


def test_ties_keep_the_tickets_own_order_so_output_is_stable():
    s = strategy(risks=[risk("AC2", ac_lines(AC)["AC2"]), risk("AC1", ac_lines(AC)["AC1"])])
    assert [r.ac_ref for r, _, _ in s.ranked_risks()] == ["AC2", "AC1"]


# ----------------------------------------------------------------- quoting

def test_quote_overlap_is_high_for_a_real_quote():
    assert quote_overlap("returns clients whose status is pending or active",
                         ac_lines(AC)["AC1"]) > 0.9


def test_quote_overlap_is_low_for_a_fabricated_quote():
    assert quote_overlap("must log every request to the audit trail for compliance",
                         ac_lines(AC)["AC1"]) < 0.5


def test_a_real_ac_number_with_a_fabricated_quote_is_caught():
    """The check the phantom-reference check cannot do on its own."""
    s = strategy(risks=[risk("AC1", "The system shall encrypt all data at rest."),
                        risk("AC2", ac_lines(AC)["AC2"]), risk("AC3", ac_lines(AC)["AC3"])])
    report = check_strategy(s, AC)
    assert any("AC1" in m for m in report.misquoted)
    assert not report.is_clean()


# ----------------------------------------------------------------- coverage

def test_a_clean_strategy_is_clean():
    assert check_strategy(strategy(), AC).is_clean()


def test_invented_ac_is_caught():
    lines = ac_lines(AC)
    s = strategy(risks=[risk(r, lines[r]) for r in ("AC1", "AC2", "AC3")]
                 + [risk("AC9", "an invented criterion about performance")])
    report = check_strategy(s, AC)
    assert report.phantom_refs and "AC9" in report.phantom_refs[0]


def test_a_skipped_criterion_is_caught():
    lines = ac_lines(AC)
    report = check_strategy(strategy(risks=[risk(r, lines[r]) for r in ("AC1", "AC2")]), AC)
    assert report.unassessed_ac == ["AC3"]
    assert report.assessment_rate == pytest.approx(66.7, abs=0.1)


def test_judging_the_same_criterion_twice_is_caught():
    lines = ac_lines(AC)
    s = strategy(risks=[risk(r, lines[r]) for r in ("AC1", "AC2", "AC3", "AC1")])
    assert check_strategy(s, AC).duplicate_refs == ["AC1"]


# ----------------------------------------------------------------- placement

def test_defaulting_everything_to_e2e_is_flagged():
    s = strategy(placements=[placement(level="e2e"), placement(level="e2e")])
    report = check_strategy(s, AC)
    assert any("e2e" in issue for issue in report.issues)


def test_a_mixed_placement_is_not_flagged():
    s = strategy(placements=[placement(level="unit"), placement(level="e2e")])
    assert not any("defaulted" in issue for issue in check_strategy(s, AC).issues)
    assert E2E_SHARE_WARNING >= 0.5


def test_placement_citing_an_unknown_case_is_caught():
    s = strategy(placements=[placement(tc_id="TC99")])
    report = check_strategy(s, AC, suite_tc_ids={"TC01"})
    assert any("TC99" in issue for issue in report.issues)


def test_no_placements_at_all_is_an_issue():
    assert any("placements" in i for i in check_strategy(strategy(placements=[]), AC).issues)


# ----------------------------------------------------------------- the rest

def test_blast_radius_must_be_a_question():
    s = strategy(blast=[BlastRadiusQuestion(
        question="The mobile client does not use this endpoint.", why_it_matters=LONG)])
    assert any("assertion" in i for i in check_strategy(s, AC).issues)


def test_a_label_is_not_a_rationale():
    bad = risk("AC1", ac_lines(AC)["AC1"])
    bad.impact_rationale = "Important."
    lines = ac_lines(AC)
    s = strategy(risks=[bad, risk("AC2", lines["AC2"]), risk("AC3", lines["AC3"])])
    assert any("impact_rationale" in i for i in check_strategy(s, AC).issues)


def test_skipping_a_test_must_name_what_covers_it():
    s = strategy(skips=[DoNotWrite(description="a UI test", reason="duplicate", covered_by="")])
    assert any("covers it" in i for i in check_strategy(s, AC).issues)


def test_missing_exit_criteria_is_an_issue():
    assert any("exit criteria" in i for i in check_strategy(strategy(exits=[]), AC).issues)


def test_ac_lines_handles_wrapped_criteria():
    wrapped = "AC1: a criterion that continues\n    onto a second line.\nAC2: another."
    assert "second line" in ac_lines(wrapped)["AC1"]
    assert ac_lines(wrapped)["AC2"] == "another."


# ----------------------------------------------------------------- the CLI

def test_cli_runs_end_to_end_with_the_model_stubbed(tmp_path, monkeypatch, capsys):
    """Proves the CLI wiring - golden loading, validation, render, exit code -
    without an API key. Only the model call is replaced."""
    import json as _json

    from src import strategy as strategy_module

    lines = ac_lines(AC)
    stub = {
        "ticket_summary": "A ticket.",
        "risks": [risk(r, lines[r]).model_dump() for r in ("AC1", "AC2", "AC3")],
        "placements": [placement().model_dump()],
        "blast_radius": [BlastRadiusQuestion(
            question="Who else calls this?", why_it_matters=LONG).model_dump()],
        "do_not_write": [DoNotWrite(
            description="a UI test", reason="out_of_scope", covered_by="nothing").model_dump()],
        "exit_criteria": ["All named tests pass."],
    }
    monkeypatch.setattr(strategy_module, "generate_strategy",
                        lambda ac_text, suite=None, model=None: stub)

    ac_file = tmp_path / "ticket.txt"
    ac_file.write_text(AC, encoding="utf-8")
    out_file = tmp_path / "strategy.json"
    monkeypatch.setattr("sys.argv", ["strategy", str(ac_file), "--out", str(out_file)])

    code = strategy_module._main()

    assert code == 0, "a clean strategy must exit 0"
    assert out_file.exists(), "the strategy was not written"
    assert _json.loads(out_file.read_text())["ticket_summary"] == "A ticket."
    out = capsys.readouterr().out
    assert "RISK RANKING" in out
    assert "CLEAN" in out


def test_cli_exits_nonzero_when_the_strategy_is_not_clean(tmp_path, monkeypatch, capsys):
    from src import strategy as strategy_module

    lines = ac_lines(AC)
    stub = {
        "ticket_summary": "A ticket.",
        # AC3 never judged, and AC9 invented.
        "risks": [risk("AC1", lines["AC1"]).model_dump(),
                  risk("AC2", lines["AC2"]).model_dump(),
                  risk("AC9", "an invented criterion").model_dump()],
        "placements": [placement().model_dump()],
        "blast_radius": [BlastRadiusQuestion(
            question="Who else calls this?", why_it_matters=LONG).model_dump()],
        "do_not_write": [],
        "exit_criteria": ["Done."],
    }
    monkeypatch.setattr(strategy_module, "generate_strategy",
                        lambda ac_text, suite=None, model=None: stub)

    ac_file = tmp_path / "ticket.txt"
    ac_file.write_text(AC, encoding="utf-8")
    monkeypatch.setattr("sys.argv",
                        ["strategy", str(ac_file), "--out", str(tmp_path / "s.json")])

    assert strategy_module._main() == 1
    out = capsys.readouterr().out
    assert "INVENTED AC" in out
    assert "NOT CLEAN" in out
