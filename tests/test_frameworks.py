"""The framework registry, and the guarantee that v1 did not change."""

from pathlib import Path

import pytest

from evals.checks import structural_issues
from evals.schemas import TIERS
from src.frameworks import FRAMEWORKS, V1, V2, get_framework
from tests.conftest import make_case, make_suite

SNAPSHOT = Path(__file__).parent / "fixtures" / "v1_system_prompt.txt"


def test_v1_prompt_is_unchanged():
    """v1 is the default and past results must stay comparable.

    If this fails you have altered the default framework's prompt. That may be
    intentional - but it invalidates every eval report generated before the
    change, so update the snapshot deliberately, not to make a test go green.
    """
    assert V1.system_prompt == SNAPSHOT.read_text(encoding="utf-8")


def test_v1_still_has_its_nine_layers():
    assert V1.layer_names == (
        "UI", "Field", "Conditional", "Combination", "Action",
        "Persistence", "Integration", "Accessibility", "Ambiguity",
    )


def test_v2_splits_frontend_from_backend():
    assert len(V2.layers) == 12
    assert len(V2.layers_in_tier("Frontend")) == 6
    assert len(V2.layers_in_tier("Backend")) == 5
    assert V2.layers_in_tier("Cross") == ("Ambiguity",)


def test_both_frameworks_keep_an_ambiguity_layer():
    # Flagging rather than guessing is the point of the whole framework; a
    # version that drops it is a different tool.
    for framework in FRAMEWORKS.values():
        assert "Ambiguity" in framework.layer_names


@pytest.mark.parametrize("framework", FRAMEWORKS.values(), ids=lambda f: f.id)
def test_every_declared_layer_appears_in_its_prompt(framework):
    """Layer metadata and the prompt must not drift apart."""
    prompt = framework.system_prompt
    for layer in framework.layers:
        assert layer.name in prompt, f"{framework.id}: layer {layer.name} missing from the prompt"


@pytest.mark.parametrize("framework", FRAMEWORKS.values(), ids=lambda f: f.id)
def test_every_layer_has_a_known_tier(framework):
    for layer in framework.layers:
        assert layer.tier in TIERS


@pytest.mark.parametrize("framework", FRAMEWORKS.values(), ids=lambda f: f.id)
def test_layer_names_are_unique(framework):
    assert len(set(framework.layer_names)) == len(framework.layer_names)


def test_get_framework_defaults_to_v1():
    assert get_framework().id == "v1"
    assert get_framework(None).id == "v1"
    assert get_framework("V2").id == "v2"


def test_unknown_framework_names_the_known_ones():
    with pytest.raises(ValueError, match="v1, v2"):
        get_framework("v99")


# --- framework-aware checks ---

def test_v2_layer_is_rejected_under_v1():
    suite = make_suite([make_case("TC01", layer="Authorization", name="TC01 - Backend thing")])
    issues = structural_issues(suite, framework_id="v1")
    assert any("unknown layer 'Authorization' for framework v1" in i for i in issues)


def test_v1_layer_is_rejected_under_v2():
    suite = make_suite([make_case("TC01", layer="Conditional", name="TC01 - Frontend thing")])
    issues = structural_issues(suite, framework_id="v2")
    assert any("unknown layer 'Conditional' for framework v2" in i for i in issues)


def test_tier_that_contradicts_its_layer_is_reported():
    case = make_case("TC01", layer="ServerValidation", name="TC01 - Mislabelled")
    case["tier"] = "Frontend"
    issues = structural_issues(make_suite([case]), framework_id="v2")
    assert any("tier 'Frontend' does not match layer 'ServerValidation'" in i for i in issues)


def test_correct_tier_passes():
    case = make_case("TC01", layer="ServerValidation", name="TC01 - Correct")
    case["tier"] = "Backend"
    assert structural_issues(make_suite([case]), framework_id="v2") == []


def test_unknown_tier_is_reported():
    case = make_case("TC01", layer="Render", name="TC01 - Odd tier")
    case["tier"] = "Middleware"
    issues = structural_issues(make_suite([case]), framework_id="v2")
    assert any("unknown tier 'Middleware'" in i for i in issues)


def test_v1_suite_without_tiers_is_still_clean(clean_suite):
    assert structural_issues(clean_suite, framework_id="v1") == []
