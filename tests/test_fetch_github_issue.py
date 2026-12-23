"""Offline tests for the real-issue fetcher's parsing (no network)."""

import pytest

from evals.fetch_github_issue import (
    build_case,
    extract_acceptance_criteria,
    parse_target,
    strip_html_comments,
)

BODY_WITH_AC = """### Description:

I'd like to create and save reusable email templates.

### Acceptance criteria:

1. Users can save an email as a template and give it a name.
2. Saved templates are available for future sends.
3. Personalization variables are replaced with each recipient's data.
"""


def test_parse_target_accepts_a_url():
    assert parse_target("https://github.com/twentyhq/twenty/issues/28910") == ("twentyhq", "twenty", 28910)


def test_parse_target_accepts_short_form():
    assert parse_target("calcom/cal.com#1234") == ("calcom", "cal.com", 1234)


def test_parse_target_rejects_nonsense():
    with pytest.raises(SystemExit):
        parse_target("just some words")


def test_extract_acceptance_criteria_reads_the_numbered_list():
    assert extract_acceptance_criteria(BODY_WITH_AC) == [
        "Users can save an email as a template and give it a name.",
        "Saved templates are available for future sends.",
        "Personalization variables are replaced with each recipient's data.",
    ]


def test_extract_handles_ac_prefixed_and_bulleted_lines():
    body = "Acceptance Criteria\n- AC1: first thing\n- AC2: second thing\n- AC3: third thing"
    assert extract_acceptance_criteria(body) == ["first thing", "second thing", "third thing"]


def test_extract_returns_empty_when_there_is_no_ac_section():
    assert extract_acceptance_criteria("Just a bug report with no criteria.") == []


def test_strip_html_comments_removes_issue_templates():
    assert strip_html_comments("<!-- do not delete -->\nReal text").strip() == "Real text"


def test_build_case_numbers_the_ac_lines():
    issue = {"title": "Save and reuse email templates", "body": BODY_WITH_AC,
             "html_url": "https://github.com/twentyhq/twenty/issues/28910", "state": "closed"}
    case = build_case("twentyhq", "twenty", 28910, issue, "real_twenty_28910")

    assert "AC1: Users can save an email as a template" in case["acceptance_criteria"]
    assert "AC3: Personalization variables" in case["acceptance_criteria"]
    assert "REAL REQUIREMENT" in case["source"]
    assert case["expected_scenarios"][0]["description"].startswith("TODO")


def test_build_case_flags_an_issue_with_no_criteria():
    issue = {"title": "Something broke", "body": "it does not work", "html_url": "u", "state": "open"}
    case = build_case("o", "r", 1, issue, "c")
    assert "No numbered AC found" in case["source"]
    assert "TODO" in case["acceptance_criteria"]
