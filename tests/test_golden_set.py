"""The golden set is data, and data rots. These checks run offline in CI."""

import json
from pathlib import Path

import pytest

from evals.coverage import parse_ac_ids
from evals.schemas import LAYERS

GOLDEN_DIR = Path(__file__).resolve().parent.parent / "evals" / "golden"
GOLDEN_FILES = sorted(GOLDEN_DIR.glob("*.json"))

REQUIRED_KEYS = {
    "id", "title", "source", "acceptance_criteria",
    "required_layers", "min_cases", "expected_scenarios",
}


def test_golden_directory_is_not_empty():
    assert GOLDEN_FILES, f"no golden cases found in {GOLDEN_DIR}"


@pytest.mark.parametrize("path", GOLDEN_FILES, ids=lambda p: p.stem)
def test_golden_case_is_well_formed(path):
    case = json.loads(path.read_text(encoding="utf-8"))

    missing = REQUIRED_KEYS - case.keys()
    assert not missing, f"{path.name}: missing keys {sorted(missing)}"

    assert case["id"] == path.stem, f"{path.name}: id must match the filename"

    ac_ids = parse_ac_ids(case["acceptance_criteria"])
    assert len(ac_ids) >= 3, f"{path.name}: expected at least 3 numbered AC lines, found {ac_ids}"
    assert ac_ids == [f"AC{i}" for i in range(1, len(ac_ids) + 1)], (
        f"{path.name}: AC lines must be numbered AC1..AC{len(ac_ids)} with no gaps, got {ac_ids}"
    )

    unknown = [layer for layer in case["required_layers"] if layer not in LAYERS]
    assert not unknown, f"{path.name}: unknown required_layers {unknown}"

    assert isinstance(case["min_cases"], int) and case["min_cases"] > 0

    scenarios = case["expected_scenarios"]
    assert scenarios, f"{path.name}: expected_scenarios is empty"

    ids = [s["id"] for s in scenarios]
    assert len(ids) == len(set(ids)), f"{path.name}: duplicate scenario ids"
    assert ids == [f"S{i}" for i in range(1, len(ids) + 1)], (
        f"{path.name}: scenario ids must be S1..S{len(ids)} with no gaps, got {ids}"
    )
    for scenario in scenarios:
        assert scenario["description"].strip(), f"{path.name}: {scenario['id']} has no description"
