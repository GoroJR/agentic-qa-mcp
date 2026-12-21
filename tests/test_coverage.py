"""Offline tests for AC traceability coverage."""

from evals.coverage import ac_coverage, cited_ac_ids, parse_ac_ids
from tests.conftest import make_case, make_suite

AC_TEXT = """\
User Story: Guest books a room

Acceptance Criteria:
AC1: Guest can select check-in and check-out dates
AC2: Check-out must be after check-in
AC3: Guest can filter rooms by bed type
AC4: Booking summary shows the total price before taxes
"""


def test_parse_ac_ids_reads_declared_lines():
    assert parse_ac_ids(AC_TEXT) == ["AC1", "AC2", "AC3", "AC4"]


def test_parse_ac_ids_handles_padding_and_separators():
    text = "AC 1 - first\nAC02) second\nac3. third"
    assert parse_ac_ids(text) == ["AC1", "AC2", "AC3"]


def test_parse_ac_ids_ignores_mid_sentence_mentions():
    # "per AC2" inside prose is a citation, not a declaration of a new AC line.
    assert parse_ac_ids("AC1: the thing\nThis follows from AC2 in the other ticket") == ["AC1"]


def test_cited_ac_ids_extracts_multiple_refs():
    assert cited_ac_ids("AC2, AC03 and AC 4") == ["AC2", "AC3", "AC4"]
    assert cited_ac_ids("Mockup-derived") == []
    assert cited_ac_ids("") == []


def test_full_coverage_reports_100_percent():
    suite = make_suite([
        make_case("TC01", name="TC01 - Dates", ac_ref="AC1"),
        make_case("TC02", name="TC02 - Order", ac_ref="AC2"),
        make_case("TC03", name="TC03 - Filter", ac_ref="AC3"),
        make_case("TC04", name="TC04 - Total", ac_ref="AC4"),
    ])
    report = ac_coverage(AC_TEXT, suite)
    assert report.pct == 100.0
    assert report.uncovered == []
    assert report.covered["AC1"] == ["TC01"]


def test_uncovered_ac_lines_are_listed_in_ac_order():
    suite = make_suite([make_case("TC01", name="TC01 - Dates", ac_ref="AC1")])
    report = ac_coverage(AC_TEXT, suite)
    assert report.uncovered == ["AC2", "AC3", "AC4"]
    assert report.pct == 25.0


def test_one_case_can_cover_several_ac_lines():
    suite = make_suite([make_case("TC01", name="TC01 - Dates", ac_ref="AC1 and AC2")])
    report = ac_coverage(AC_TEXT, suite)
    assert report.covered == {"AC1": ["TC01"], "AC2": ["TC01"]}


def test_phantom_ref_is_flagged_and_not_counted_as_coverage():
    suite = make_suite([make_case("TC01", name="TC01 - Invented", ac_ref="AC9")])
    report = ac_coverage(AC_TEXT, suite)
    assert report.phantom_refs == {"TC01": ["AC9"]}
    assert report.covered == {}
    assert report.pct == 0.0


def test_mockup_derived_is_separated_from_untraceable():
    suite = make_suite([
        make_case("TC01", name="TC01 - From mockup", ac_ref="Mockup-derived",
                  comments="Mockup shows a Clear filters link absent from the AC."),
        make_case("TC02", name="TC02 - No reference", ac_ref="General UX check"),
    ])
    report = ac_coverage(AC_TEXT, suite)
    assert report.mockup_derived == ["TC01"]
    assert report.untraceable == ["TC02"]


def test_empty_ac_text_yields_zero_not_a_crash():
    report = ac_coverage("", make_suite([make_case()]))
    assert report.ac_ids == []
    assert report.pct == 0.0


def test_summary_and_dict_are_renderable():
    report = ac_coverage(AC_TEXT, make_suite([make_case("TC01", name="TC01 - Dates", ac_ref="AC1")]))
    assert "AC coverage 25%" in report.summary()
    assert report.to_dict()["uncovered"] == ["AC2", "AC3", "AC4"]
