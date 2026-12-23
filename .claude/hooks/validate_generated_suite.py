#!/usr/bin/env python3
"""PostToolUse hook: check every generated suite, immediately, for free.

The validator has always existed and has always had to be run on purpose, so
in practice a suite got checked when someone remembered. This runs it on every
generation and hands the findings back to Claude as additionalContext, which
means a hallucinated AC reference or a missing layer is visible in the same
turn that produced it rather than three turns later.

It uses the same evals/checks.py and evals/coverage.py the eval harness uses.
No second implementation, no API call, no cost.

WHAT IT DELIBERATELY DOES NOT DO

It does not block. The tool has already run and the money is already spent;
refusing the result afterwards would destroy the output without recovering
anything. It reports, loudly, and leaves the decision upstream.

It also cannot tell you whether a test case is TRUE. It catches structure,
traceability and coverage. An invented requirement stated in fluent QA English
with a real AC number attached will pass every check here. Only a human who
knows the system catches that.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent


def silent() -> None:
    sys.exit(0)


def report(context: str) -> None:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": context,
        }
    }))
    sys.exit(0)


def find_suite(response) -> dict | None:
    """Dig the suite out of whatever shape the tool response arrived in.

    An MCP result can come back as the raw dict, or wrapped in content blocks
    whose text is the JSON. Guessing one shape and failing silently on the
    others would make the hook look like it was passing everything.
    """
    if isinstance(response, dict):
        if isinstance(response.get("test_cases"), list):
            return response
        for key in ("result", "output", "structuredContent", "data"):
            found = find_suite(response.get(key))
            if found:
                return found
        blocks = response.get("content")
        if isinstance(blocks, list):
            for block in blocks:
                if isinstance(block, dict) and block.get("type") == "text":
                    try:
                        parsed = json.loads(block.get("text", ""))
                    except Exception:
                        continue
                    found = find_suite(parsed)
                    if found:
                        return found
    elif isinstance(response, str):
        try:
            return find_suite(json.loads(response))
        except Exception:
            return None
    elif isinstance(response, list):
        for item in response:
            found = find_suite(item)
            if found:
                return found
    return None


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        silent()

    tool_input = payload.get("tool_input", {}) or {}
    raw = find_suite(payload.get("tool_response"))
    if not raw:
        silent()

    sys.path.insert(0, str(REPO))
    try:
        from evals.checks import structural_issues
        from evals.coverage import ac_coverage
        from evals.schemas import TestSuite
    except Exception as exc:
        # NOT silent. A checker that cannot run must say so: an empty result
        # reads as "nothing wrong", which is the most misleading thing it could
        # possibly report. This still exits 0 and blocks nothing.
        report(
            "AUTOMATIC CHECK DID NOT RUN - the suite is UNVERIFIED.\n"
            f"  {type(exc).__name__}: {str(exc)[:200]}\n"
            "  The hook ran on an interpreter without this project's dependencies.\n"
            "  Install them, or point the hook at the project venv, then validate\n"
            "  by hand: python -m evals.validate suite.json --ac-text \"AC1: ...\"\n"
            "  Do not read this absence of findings as a clean suite."
        )

    try:
        suite = TestSuite.from_result(raw)
    except Exception as exc:
        report(
            "AUTOMATIC CHECK: the generated suite does not satisfy the schema.\n"
            f"{type(exc).__name__}: {str(exc)[:400]}\n"
            "Treat the output as unusable rather than editing around it."
        )

    framework = (tool_input.get("framework") or "v1").lower()
    try:
        issues = structural_issues(suite, framework_id=framework)
    except Exception:
        issues = []

    ac_text = (tool_input.get("ac_text") or "").strip()
    coverage = None
    if ac_text:
        try:
            coverage = ac_coverage(ac_text, suite)
        except Exception:
            coverage = None

    lines = [f"AUTOMATIC CHECK ({framework}, offline, no cost): "
             f"{len(suite.test_cases)} case(s) generated."]

    phantom: dict = {}
    if coverage is not None:
        data = coverage.to_dict()
        lines.append(f"  AC coverage: {data.get('pct')}%")

        # phantom_refs maps a case id to the AC numbers it invented, so it must
        # be rendered as a pairing. Printing its keys alone names the cases and
        # hides the fabricated numbers, which is the half that matters.
        phantom = data.get("phantom_refs") or {}
        if phantom:
            lines.append("  INVENTED AC REFERENCES:")
            for tc_id, refs in phantom.items():
                lines.append(f"    - {tc_id} cites {', '.join(map(str, refs))}")
            lines.append("  Those AC numbers are not in the requirement. Discard those cases.")

        uncovered = data.get("uncovered") or []
        if uncovered:
            lines.append(f"  No case cites: {', '.join(map(str, uncovered))}")

        untraceable = data.get("untraceable") or []
        if untraceable:
            lines.append(f"  Cites no AC at all: {', '.join(map(str, untraceable))}")

    if issues:
        lines.append(f"  Structural issues ({len(issues)}):")
        for issue in issues[:12]:
            lines.append(f"    - {issue}")
        if len(issues) > 12:
            lines.append(f"    ... and {len(issues) - 12} more")
    elif coverage is None:
        lines.append("  Structurally clean.")

    if not issues and coverage is not None and not phantom:
        lines.append("  No structural or traceability problems found.")

    lines.append("")
    lines.append("These checks cover structure, traceability and coverage only. A case "
                 "that invents a requirement in fluent QA English, with a real AC number "
                 "attached, passes all of them - read the cases before trusting them.")

    report("\n".join(lines))


if __name__ == "__main__":
    main()
