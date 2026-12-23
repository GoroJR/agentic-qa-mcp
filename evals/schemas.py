"""
Pydantic schemas for the test suite shape produced by
`src.test_generator.generate_test_cases`.

The generator returns plain dicts (it has to: it parses raw JSON off the model).
The eval harness validates those dicts into these models so every check
downstream can rely on the fields existing and having the right types.

Layer names depend on which framework generated the suite, so validation of the
`layer` field lives in `evals/checks.py` where the framework is known, not in
the model itself. The model's job is shape; the checks' job is meaning.
"""

from typing import List

from pydantic import BaseModel, ConfigDict, Field

from src.frameworks import get_framework

# v1's layers, kept as a module-level name because the golden-set tests and
# older code refer to it. New code should ask a Framework for its layers.
LAYERS: tuple[str, ...] = get_framework("v1").layer_names

PRIORITIES: tuple[str, ...] = ("High", "Medium", "Low")

TIERS: tuple[str, ...] = ("Frontend", "Backend", "Cross")

# Value the generator uses in `ac_ref` when a case comes from a mockup rather
# than from an AC line.
MOCKUP_DERIVED = "Mockup-derived"


class TestCase(BaseModel):
    """One generated test case."""

    __test__ = False  # stop pytest collecting this as a test class

    model_config = ConfigDict(extra="forbid")

    tc_id: str
    layer: str
    name: str
    description: str = ""
    steps: str
    expected: str
    priority: str = ""
    ac_ref: str = ""
    comments: str = ""
    # v2 and later carry a tier. v1 suites leave it empty, and the checks
    # backfill it from the framework rather than treating it as a defect.
    tier: str = ""


class TestSuite(BaseModel):
    """A full generated suite."""

    __test__ = False

    model_config = ConfigDict(extra="forbid")

    test_cases: List[TestCase] = Field(default_factory=list)

    @classmethod
    def from_result(cls, result: dict) -> "TestSuite":
        """Validate a raw `generate_test_cases` return value into a TestSuite."""
        return cls.model_validate(result)

    def by_layer(self, framework_id: str | None = None) -> dict[str, List[TestCase]]:
        """Group cases by layer, in the framework's order, then any unknown layers."""
        known = get_framework(framework_id).layer_names
        grouped: dict[str, List[TestCase]] = {layer: [] for layer in known}
        for case in self.test_cases:
            grouped.setdefault(case.layer, []).append(case)
        return grouped

    def layer_counts(self, framework_id: str | None = None) -> dict[str, int]:
        return {layer: len(cases) for layer, cases in self.by_layer(framework_id).items()}

    def tier_counts(self, framework_id: str | None = None) -> dict[str, int]:
        """How many cases landed on each tier. The headline number for v2."""
        framework = get_framework(framework_id)
        counts = {tier: 0 for tier in TIERS}
        for case in self.test_cases:
            tier = case.tier or framework.tier_of(case.layer) or "Unknown"
            counts[tier] = counts.get(tier, 0) + 1
        return counts
