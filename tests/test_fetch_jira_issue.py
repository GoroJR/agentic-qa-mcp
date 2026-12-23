"""Offline tests for the public-Jira fetcher's parsing (no network)."""

import pytest

from evals.fetch_jira_issue import (
    DEFAULT_BASE,
    build_case,
    extract_acceptance_criteria,
    flatten_wiki,
    parse_target,
)

# Shaped like the real FINERACT-3568 description.
WIKI = """*As a* Fineract API consumer,
*I want* to retrieve clients whose lifecycle status matches any status I specify,
*so that* I can page through one correctly counted list.
h2. Background

{{GET /v1/clients}} accepts one case-insensitive status name.
h2. Acceptance Criteria
 * {{GET /v1/clients?status=pending,active}} returns matching clients.
 * Omitting {{status}} preserves the existing unfiltered behavior.
 * Repeating a status does not increase {{{}totalFilteredRecords{}}}.
"""


def test_parse_target_reads_a_browse_url():
    base, key = parse_target("https://issues.apache.org/jira/browse/FINERACT-3568", None)
    assert base == "https://issues.apache.org/jira"
    assert key == "FINERACT-3568"


def test_parse_target_accepts_a_bare_key_and_defaults_to_apache():
    assert parse_target("FINERACT-3568", None) == (DEFAULT_BASE, "FINERACT-3568")


def test_parse_target_honours_a_custom_base():
    base, key = parse_target("proj-12", "https://jira.example.com/")
    assert base == "https://jira.example.com"
    assert key == "PROJ-12"


def test_parse_target_rejects_nonsense():
    with pytest.raises(SystemExit):
        parse_target("not an issue", None)


def test_flatten_wiki_unwraps_monospace_and_escapes():
    assert flatten_wiki("{{GET /v1/clients}}") == "GET /v1/clients"
    assert flatten_wiki("{{{}totalFilteredRecords{}}}") == "totalFilteredRecords"


def test_flatten_wiki_strips_bold_and_italic_but_keeps_text():
    assert flatten_wiki("*As a* consumer") == "As a consumer"
    assert flatten_wiki("_emphasis_ here") == "emphasis here"


def test_flatten_wiki_turns_headings_into_labels():
    assert "Background:" in flatten_wiki("h2. Background")


def test_flatten_wiki_keeps_links_text_only():
    assert flatten_wiki("see [the docs|https://example.com]") == "see the docs"


def test_flatten_wiki_handles_empty_input():
    assert flatten_wiki("") == ""
    assert flatten_wiki(None) == ""


def test_extract_acceptance_criteria_reads_the_bullets():
    criteria = extract_acceptance_criteria(flatten_wiki(WIKI))
    assert len(criteria) == 3
    assert criteria[0].startswith("GET /v1/clients?status=pending,active")
    assert "totalFilteredRecords" in criteria[2]


def test_extract_returns_empty_without_an_ac_section():
    assert extract_acceptance_criteria("Just a description.") == []


def test_build_case_numbers_the_ac_and_keeps_the_story_as_context():
    issue = {"fields": {"summary": "Filter the client list", "description": WIKI,
                        "issuetype": {"name": "New Feature"}, "status": {"name": "In Progress"}}}
    case = build_case(DEFAULT_BASE, "FINERACT-3568", issue, "real_fineract_3568")

    ac = case["acceptance_criteria"]
    assert "AC1: GET /v1/clients?status=pending,active" in ac
    assert "AC3: Repeating a status" in ac
    # The user story and background stay above the AC block.
    assert "As a Fineract API consumer" in ac
    assert "Background:" in ac
    assert "REAL REQUIREMENT, REAL JIRA" in case["source"]
    assert "FINERACT-3568" in case["source"]
    assert case["expected_scenarios"][0]["description"].startswith("TODO")


def test_build_case_flags_an_issue_with_no_criteria():
    issue = {"fields": {"summary": "Something broke", "description": "it does not work",
                        "issuetype": {"name": "Bug"}, "status": {"name": "Open"}}}
    case = build_case(DEFAULT_BASE, "X-1", issue, "c")
    assert "No AC bullets found" in case["source"]
    assert "TODO" in case["acceptance_criteria"]
