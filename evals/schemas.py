"""
Pydantic schemas for the 9-layer test suite shape produced by
`src.test_generator.generate_test_cases`.

The generator returns plain dicts (it has to: it parses raw JSON off the model).
The eval harness validates those dicts into these models so every check
downstream can rely on the fields existing and having the right types.
"""

from typing import List

from pydantic import BaseModel, ConfigDict, Field

# The 9 layers, in framework order. Order matters: reports render in this order.
LAYERS: tuple[str, ...] = (
    "UI",
    "Field",
    "Conditional",
    "Combination",
    "Action",
    "Persistence",
    "Integration",
    "Accessibility",
    "Ambiguity",
)

PRIORITIES: tuple[str, ...] = ("High", "Medium", "Low")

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


class TestSuite(BaseModel):
    """A full generated suite."""

    __test__ = False

    model_config = ConfigDict(extra="forbid")

    test_cases: List[TestCase] = Field(default_factory=list)

    @classmethod
    def from_result(cls, result: dict) -> "TestSuite":
        """Validate a raw `generate_test_cases` return value into a TestSuite."""
        return cls.model_validate(result)

    def by_layer(self) -> dict[str, List[TestCase]]:
        """Group cases by layer, in LAYERS order, then any unknown layers."""
        grouped: dict[str, List[TestCase]] = {layer: [] for layer in LAYERS}
        for case in self.test_cases:
            grouped.setdefault(case.layer, []).append(case)
        return {layer: cases for layer, cases in grouped.items() if cases or layer in LAYERS}

    def layer_counts(self) -> dict[str, int]:
        return {layer: len(cases) for layer, cases in self.by_layer().items()}
