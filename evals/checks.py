"""
Deterministic structural checks on a generated suite.

No LLM, no API key, no cost. These are the checks that run on every push:
they catch the failure modes that make a suite unusable for a real QA team
(broken ids, wrong layer names, one-step "tests", ambiguity flagged with no
explanation) without anyone having to read 60 test cases by hand.

`structural_issues(suite)` returns a list of human-readable problems.
Empty list means clean.
"""

import re
from typing import List

from evals.schemas import MOCKUP_DERIVED, PRIORITIES, TIERS, TestCase, TestSuite
from src.frameworks import Framework, get_framework

TC_ID_PATTERN = re.compile(r"^TC(\d{2,})$")

# "1. do a thing" / "2) do another" - the generator is told to emit numbered
# steps separated by newlines.
STEP_PATTERN = re.compile(r"^\s*\d+[.)]\s*\S")

MIN_STEPS = 2


def _numbered_steps(steps: str) -> List[str]:
    """Return the numbered step lines found in a `steps` string."""
    return [line for line in steps.splitlines() if STEP_PATTERN.match(line)]


def _case_issues(case: TestCase, framework: Framework) -> List[str]:
    issues: List[str] = []
    cid = case.tc_id or "<missing tc_id>"
    known_layers = framework.layer_names

    if not TC_ID_PATTERN.match(case.tc_id):
        issues.append(f"{cid}: tc_id does not match TCnn format")

    if case.layer not in known_layers:
        issues.append(
            f"{cid}: unknown layer {case.layer!r} for framework {framework.id} "
            f"(expected one of {', '.join(known_layers)})"
        )
    elif case.tier:
        # A case that says Frontend while sitting on a backend layer is usually a
        # frontend test wearing a backend label, which is how backend coverage
        # gets overcounted.
        expected_tier = framework.tier_of(case.layer)
        if case.tier not in TIERS:
            issues.append(f"{cid}: unknown tier {case.tier!r} (expected one of {', '.join(TIERS)})")
        elif case.tier != expected_tier:
            issues.append(
                f"{cid}: tier {case.tier!r} does not match layer {case.layer!r}, "
                f"which is {expected_tier}"
            )

    if not case.name.strip():
        issues.append(f"{cid}: missing name")
    elif not case.name.startswith(f"{case.tc_id} - "):
        issues.append(f"{cid}: name must start with '{case.tc_id} - '")

    steps = _numbered_steps(case.steps)
    if not steps:
        issues.append(f"{cid}: steps are not numbered '1. ...' lines")
    elif len(steps) < MIN_STEPS:
        issues.append(f"{cid}: only {len(steps)} step(s); a test case needs at least {MIN_STEPS}")

    if not case.expected.strip():
        issues.append(f"{cid}: missing expected result")

    if case.priority and case.priority not in PRIORITIES:
        issues.append(f"{cid}: priority {case.priority!r} is not one of {', '.join(PRIORITIES)}")

    if not case.ac_ref.strip():
        issues.append(f"{cid}: missing ac_ref (every case must trace to an AC line or {MOCKUP_DERIVED})")

    # The framework's whole point: Ambiguity cases exist to be read by a human,
    # so an unexplained one is worse than no case at all.
    if case.layer == "Ambiguity" and not case.comments.strip():
        issues.append(f"{cid}: Ambiguity-layer case must explain the ambiguity in comments")

    if case.ac_ref.strip() == MOCKUP_DERIVED and not case.comments.strip():
        issues.append(f"{cid}: {MOCKUP_DERIVED} case must say in comments what the mockup showed")

    return issues


def structural_issues(suite: TestSuite, framework_id: str | None = None) -> List[str]:
    """Return every structural problem in the suite; empty list means clean.

    `framework_id` selects which layer names are legal. Defaults to v1.
    """
    framework = get_framework(framework_id)

    if not suite.test_cases:
        return ["suite contains no test cases"]

    issues: List[str] = []
    seen_ids: set[str] = set()
    seen_names: set[str] = set()

    for case in suite.test_cases:
        issues.extend(_case_issues(case, framework))

        if case.tc_id in seen_ids:
            issues.append(f"{case.tc_id}: duplicate tc_id")
        seen_ids.add(case.tc_id)

        # Compare the descriptive part, not the id prefix, so TC01/TC02 with the
        # same title are caught as the padding they are.
        name_key = case.name.removeprefix(f"{case.tc_id} - ").strip().lower()
        if name_key:
            if name_key in seen_names:
                issues.append(f"{case.tc_id}: duplicate name {name_key!r}")
            seen_names.add(name_key)

    issues.extend(_sequence_issues(suite))
    return issues


def _sequence_issues(suite: TestSuite) -> List[str]:
    """tc_ids should be TC01..TCnn with no gaps - the exporter relies on it."""
    numbers = []
    for case in suite.test_cases:
        match = TC_ID_PATTERN.match(case.tc_id)
        if match:
            numbers.append(int(match.group(1)))

    if not numbers:
        return []

    expected = list(range(1, len(numbers) + 1))
    if sorted(numbers) != expected:
        missing = sorted(set(expected) - set(numbers))
        preview = ", ".join(f"TC{n:02d}" for n in missing[:5])
        if missing:
            return [f"tc_id sequence is not TC01..TC{len(numbers):02d} (missing: {preview})"]
        return [f"tc_id sequence is not TC01..TC{len(numbers):02d}"]
    return []


def missing_layers(suite: TestSuite, required: list[str]) -> List[str]:
    """Return the required layers that produced no test case at all."""
    present = {case.layer for case in suite.test_cases}
    return [layer for layer in required if layer not in present]
