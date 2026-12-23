"""Offline tests for the ground-truth miner's parsing (no git, no network)."""

import pytest

from evals.mine_ground_truth import (
    GroundTruth,
    MinedCommit,
    NAME_PATTERNS,
    classify,
    looks_like_a_test,
    to_golden_skeleton,
)


def names_in(source: str) -> list[str]:
    found: list[str] = []
    for pattern in NAME_PATTERNS:
        for match in pattern.finditer(source):
            if match.groups() and match.group(1) not in found:
                found.append(match.group(1))
    return found


# ------------------------------------------------------------- placement

@pytest.mark.parametrize("path,level", [
    ("integration-tests/src/test/java/org/x/LoanTest.java", "integration"),
    ("fineract-provider/src/test/java/org/x/ServiceTest.java", "unit"),
    ("fineract-e2e-tests-runner/src/test/resources/features/loan.feature", "behaviour"),
    ("apps/web/playwright/account-settings.spec.ts", "e2e"),
    ("packages/api/src/__tests__/client.test.ts", "unit"),
    ("tests/test_checks.py", "unit"),
    ("src/components/Button.tsx", "unknown"),
])
def test_classification(path, level):
    assert classify(path) == level


def test_production_code_is_not_a_test_file():
    assert not looks_like_a_test("src/main/java/org/x/LoanService.java")
    assert looks_like_a_test("src/test/java/org/x/LoanServiceTest.java")


# ------------------------------------------------------------- name extraction

def test_modern_junit5_names_are_found():
    """The regression that mattered: JUnit 5 dropped the 'test' prefix, so
    matching on the method name missed almost every real Java test."""
    java = """
    @Test
    void reversedSavingsTransactionMirrorsTheEntriesStoredForIt() {
    @Test
    void rejectsRecurringDepositAsFundingSource() {
    """
    found = names_in(java)
    assert "reversedSavingsTransactionMirrorsTheEntriesStoredForIt" in found
    assert "rejectsRecurringDepositAsFundingSource" in found


def test_annotations_with_arguments_and_stacking():
    java = """
    @Test(expected = IllegalArgumentException.class)
    public void rejectsNulls() {
    @ParameterizedTest
    @ValueSource(strings = {"a", "b"})
    void handlesEachValue(String value) {
    """
    found = names_in(java)
    assert "rejectsNulls" in found
    assert "handlesEachValue" in found


def test_gherkin_scenarios():
    found = names_in("  Scenario: Verify update currency with empty value\n"
                     "  Scenario Outline: parse a scenario\n")
    assert "Verify update currency with empty value" in found
    assert "parse a scenario" in found


def test_python_and_typescript_and_go():
    assert "test_rejects_duplicates" in names_in("def test_rejects_duplicates(self):")
    assert "returns both statuses" in names_in("""  it('returns both statuses', async () => {""")
    assert "excludes closed" in names_in("""  test.only("excludes closed", () => {""")
    assert "TestStatusFilter" in names_in("func TestStatusFilter(t *testing.T) {")


def test_a_plain_method_is_not_mistaken_for_a_test():
    assert "helper" not in names_in("    private void helper() {\n")


# ------------------------------------------------------------- skeleton

def test_skeleton_carries_provenance_and_source_tests():
    truth = GroundTruth(ticket="FINERACT-3195", repo="/clone")
    truth.commits = [MinedCommit(sha="abc123def456", subject="FINERACT-3195: do a thing",
                                 author_date="2026-11-05")]
    truth.by_level = {"unit": 7, "integration": 1}
    truth.test_names = {"src/test/java/x/FooTest.java": ["rejectsInvalidSavingsFunding"]}

    case = to_golden_skeleton(truth, "AC1: something.")
    assert case["id"] == "real_fineract_3195"
    assert "GROUND TRUTH" in case["source"]
    assert "abc123def4" in case["source"]
    assert case["real_placement"] == {"unit": 7, "integration": 1}

    scenario = case["expected_scenarios"][0]
    assert scenario["source_test"].endswith("::rejectsInvalidSavingsFunding")
    assert scenario["level"] == "unit"
    # The camelCase name is made readable without losing the original.
    assert "rejects" in scenario["description"].lower()


def test_skeleton_flags_missing_ac_rather_than_inventing_it():
    truth = GroundTruth(ticket="X-1", repo="/clone")
    truth.commits = [MinedCommit(sha="a" * 40, subject="X-1: thing", author_date="2026-01-01")]
    assert "TODO" in to_golden_skeleton(truth)["acceptance_criteria"]
