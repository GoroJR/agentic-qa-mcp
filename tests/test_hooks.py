"""Tests for the generation hooks.

The governing rule: a hook must never cost you a generation. Every test here
that feeds garbage in asserts the hook stays out of the way, because a cost
estimator that blocks work, or a validator that rejects a good suite because it
could not parse the response shape, is worse than not having one.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parent.parent / ".claude" / "hooks"
PRE = HOOKS / "estimate_generation_cost.py"
POST = HOOKS / "validate_generated_suite.py"

AC = "AC1: Users can filter by status\nAC2: Invalid values are rejected\nAC3: Read-only users cannot change status"


def run_hook(script: Path, payload: dict) -> tuple[int, dict | None]:
    result = subprocess.run(
        [sys.executable, str(script)],
        input=json.dumps(payload), capture_output=True, text=True, timeout=60,
    )
    out = None
    if result.stdout.strip():
        try:
            out = json.loads(result.stdout)
        except json.JSONDecodeError:
            pytest.fail(f"hook printed non-JSON to stdout: {result.stdout[:200]!r}")
    return result.returncode, out


def case(tc_id, ac_ref="AC1", name=None, steps="1. first\n2. second", layer="Field"):
    return {
        "tc_id": tc_id, "layer": layer, "name": name or f"{tc_id} - checks {ac_ref or 'nothing'} for {tc_id}",
        "description": "d", "steps": steps, "expected": "e",
        "priority": "High", "ac_ref": ac_ref, "comments": "",
    }


# =========================================================== the cost hook

def test_it_asks_rather_than_allowing_or_denying():
    code, out = run_hook(PRE, {
        "tool_name": "mcp__agentic-qa__generate_qa_test_cases",
        "tool_input": {"ac_text": AC, "framework": "v2"},
    })
    assert code == 0, "a PreToolUse hook that exits non-zero can block the call"
    assert out["hookSpecificOutput"]["hookEventName"] == "PreToolUse"
    assert out["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_the_reason_carries_a_number_the_user_can_decide_on():
    _, out = run_hook(PRE, {
        "tool_name": "mcp__agentic-qa__generate_qa_test_cases",
        "tool_input": {"ac_text": AC, "framework": "v2"},
    })
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "estimated cost" in reason
    assert "$" in reason
    assert "claude-sonnet-5-6" in reason
    assert "3 line(s)" in reason, "it must reflect the real acceptance criteria"


def test_the_framework_asked_for_is_the_one_priced():
    """Pricing both frameworks when the caller named one would overstate it."""
    _, v1 = run_hook(PRE, {"tool_name": "mcp__agentic-qa__generate_qa_test_cases",
                           "tool_input": {"ac_text": AC, "framework": "v1"}})
    _, v2 = run_hook(PRE, {"tool_name": "mcp__agentic-qa__generate_qa_test_cases",
                           "tool_input": {"ac_text": AC, "framework": "v2"}})
    assert "(v1)" in v1["hookSpecificOutput"]["permissionDecisionReason"]
    assert "(v2)" in v2["hookSpecificOutput"]["permissionDecisionReason"]


def test_a_strategy_call_is_priced_as_a_strategy():
    _, out = run_hook(PRE, {
        "tool_name": "mcp__agentic-qa__generate_test_strategy",
        "tool_input": {"ac_text": AC},
    })
    assert "test strategy" in out["hookSpecificOutput"]["permissionDecisionReason"]


def test_an_expensive_call_says_so_loudly():
    huge = "\n".join(f"AC{i}: a criterion with a good deal of text in it" for i in range(1, 400))
    _, out = run_hook(PRE, {"tool_name": "mcp__agentic-qa__generate_qa_test_cases",
                            "tool_input": {"ac_text": huge, "framework": "v2"}})
    assert "NOTE:" in out["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.parametrize("payload", [
    {},                                                            # no input at all
    {"tool_name": "x", "tool_input": {}},                          # no ac_text
    {"tool_name": "x", "tool_input": {"ac_text": "   "}},           # blank ac_text
    {"tool_name": "x", "tool_input": {"ac_text": AC, "framework": "nonsense"}},
])
def test_it_gets_out_of_the_way_rather_than_blocking(payload):
    """The rule: the only thing a broken estimator costs you is the estimate."""
    code, out = run_hook(PRE, payload)
    assert code == 0
    if out is not None:
        assert out["hookSpecificOutput"]["permissionDecision"] != "deny"


def test_malformed_stdin_does_not_block():
    result = subprocess.run([sys.executable, str(PRE)], input="not json",
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0
    assert result.stdout.strip() == ""


# =========================================================== the validator

def test_a_clean_suite_is_reported_as_clean():
    code, out = run_hook(POST, {
        "tool_input": {"ac_text": AC, "framework": "v1"},
        "tool_response": {"test_cases": [case("TC01", "AC1"), case("TC02", "AC2"),
                                         case("TC03", "AC3")]},
    })
    assert code == 0
    context = out["hookSpecificOutput"]["additionalContext"]
    assert "No structural or traceability problems found." in context
    assert "100" in context, "full AC coverage should be reported"


def test_an_invented_ac_reference_names_the_case_and_the_number():
    """The bug this guards: phantom_refs maps case id to invented refs, so
    printing its keys alone names the cases and hides the fabricated numbers."""
    _, out = run_hook(POST, {
        "tool_input": {"ac_text": AC, "framework": "v1"},
        "tool_response": {"test_cases": [case("TC01", "AC1"), case("TC02", "AC9")]},
    })
    context = out["hookSpecificOutput"]["additionalContext"]
    assert "INVENTED AC REFERENCES" in context
    assert "TC02 cites AC9" in context


def test_a_case_tracing_to_nothing_is_reported():
    _, out = run_hook(POST, {
        "tool_input": {"ac_text": AC, "framework": "v1"},
        "tool_response": {"test_cases": [case("TC01", "AC1"), case("TC02", "")]},
    })
    assert "Cites no AC at all: TC02" in out["hookSpecificOutput"]["additionalContext"]


def test_a_suite_that_breaks_the_schema_is_called_unusable():
    _, out = run_hook(POST, {
        "tool_input": {"ac_text": AC, "framework": "v1"},
        "tool_response": {"test_cases": [{"tc_id": "TC01", "steps": ["a list, not a string"]}]},
    })
    assert "does not satisfy the schema" in out["hookSpecificOutput"]["additionalContext"]


def test_the_suite_is_found_inside_mcp_content_blocks():
    """An MCP result can arrive as content blocks whose text is the JSON.
    Handling only the bare dict would make the hook look like it passed
    everything, because it would silently find nothing to check."""
    inner = json.dumps({"test_cases": [case("TC01", "AC9")]})
    _, out = run_hook(POST, {
        "tool_input": {"ac_text": AC, "framework": "v1"},
        "tool_response": {"content": [{"type": "text", "text": inner}]},
    })
    assert "TC01 cites AC9" in out["hookSpecificOutput"]["additionalContext"]


def test_it_always_warns_that_structure_is_not_truth():
    _, out = run_hook(POST, {
        "tool_input": {"ac_text": AC, "framework": "v1"},
        "tool_response": {"test_cases": [case("TC01", "AC1")]},
    })
    context = out["hookSpecificOutput"]["additionalContext"]
    assert "invents a requirement" in context, (
        "the hook must never imply that passing these checks means the cases are true"
    )


def test_it_never_blocks_the_result_after_the_money_is_spent():
    code, out = run_hook(POST, {
        "tool_input": {"ac_text": AC, "framework": "v1"},
        "tool_response": {"test_cases": [case("TC01", "AC9", name="wrong")]},
    })
    assert code == 0
    assert "decision" not in (out or {}), "blocking afterwards destroys output without recovering spend"


@pytest.mark.parametrize("response", [None, {}, "", [], {"content": []}, "not json at all"])
def test_an_unrecognisable_response_is_passed_over_silently(response):
    result = subprocess.run(
        [sys.executable, str(POST)],
        input=json.dumps({"tool_input": {"ac_text": AC}, "tool_response": response}),
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0
    assert result.stdout.strip() == ""


# =========================================================== registration

def test_both_hooks_are_registered_and_the_matchers_are_regexes():
    settings = json.loads((HOOKS.parent / "settings.json").read_text(encoding="utf-8"))
    matchers = {m["matcher"] for m in settings["hooks"]["PreToolUse"]}
    assert "mcp__.*__(generate_qa_test_cases|generate_test_strategy)" in matchers
    assert settings["hooks"]["PostToolUse"][0]["matcher"] == "mcp__.*__generate_qa_test_cases"
    # A matcher of only word characters is compared as an exact string, so the
    # `.*` is load-bearing: "mcp__agentic-qa" alone would match no tool at all.
    for matcher in matchers:
        if matcher.startswith("mcp__"):
            assert ".*" in matcher


def test_the_existing_secret_hook_is_still_registered():
    """Adding hooks must not displace the one that stops credentials being
    committed."""
    settings = json.loads((HOOKS.parent / "settings.json").read_text(encoding="utf-8"))
    commands = [h["command"] for m in settings["hooks"]["PreToolUse"] for h in m["hooks"]]
    assert any("block-secret-commit.sh" in c for c in commands)
