"""Validate ONE generated test strategy against its ticket. Free and instant.

    python -m evals.validate_strategy strategy.json --ac ticket.txt
    python -m evals.validate_strategy strategy.json --ac ticket.txt --suite suite.json
    python -m evals.validate_strategy strategy.json --ac ticket.txt --json

Exits non-zero when the strategy is not clean, so it drops into CI or a
pre-commit hook. It calls no model and needs no API key: every check here is
arithmetic and string comparison.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from evals.strategy_checks import StrategyReport, check_strategy
from src.strategy import TestStrategy

BAR_WIDTH = 24


def load_strategy(path: Path) -> TestStrategy:
    data = json.loads(path.read_text(encoding="utf-8"))
    return TestStrategy.model_validate(data)


def load_suite_ids(path: Path | None) -> set[str] | None:
    if path is None:
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data["test_cases"] if isinstance(data, dict) else data
    return {tc.get("tc_id", "") for tc in cases if tc.get("tc_id")}


def _bar(score: float, top: float) -> str:
    if top <= 0:
        return ""
    filled = max(1, round(BAR_WIDTH * score / top))
    return "#" * filled


def render(strategy: TestStrategy, report: StrategyReport) -> str:
    out: list[str] = []
    out.append(f"Ticket: {strategy.ticket_summary}")
    out.append("")

    out.append(f"RISK RANKING  ({len(report.ranked)} criteria, scored in code)")
    top = report.ranked[0]["score"] if report.ranked else 0
    for row in report.ranked:
        flag = " SILENT" if row["failure_mode"] == "silent" else ""
        out.append(
            f"  {row['rank']}. {row['ac_ref']:<5} {row['score']:>5}  "
            f"{_bar(row['score'], top):<{BAR_WIDTH}} "
            f"{row['impact']}/{row['likelihood']}{flag}"
        )
    out.append("")

    if strategy.placements:
        out.append("PLACEMENT")
        by_level: dict[str, int] = {}
        for placement in strategy.placements:
            by_level[placement.level] = by_level.get(placement.level, 0) + 1
        for level, count in sorted(by_level.items(), key=lambda kv: -kv[1]):
            out.append(f"  {level:<12} {count}")
        split = report.automation
        out.append(f"  -> automate {split.get('automate', 0)}, "
                   f"leave manual {split.get('do_not_automate', 0)}")
        out.append("")

    out.append(f"AC assessed: {report.assessment_rate}% ({len(report.assessed_ac)}/{report.total_ac})")
    if report.unassessed_ac:
        out.append(f"  Never judged:   {', '.join(report.unassessed_ac)}")
    if report.phantom_refs:
        out.append("  INVENTED AC:")
        for phantom in report.phantom_refs:
            out.append(f"    {phantom}")
    if report.duplicate_refs:
        out.append(f"  Judged twice:   {', '.join(report.duplicate_refs)}")
    if report.misquoted:
        out.append("  MISQUOTED CRITERIA (the quote does not match the ticket):")
        for item in report.misquoted:
            out.append(f"    {item}")
    out.append("")

    out.append(f"Blast-radius questions: {len(strategy.blast_radius)}")
    for item in strategy.blast_radius[:5]:
        out.append(f"  - {item.question}")
    if len(strategy.blast_radius) > 5:
        out.append(f"  ... and {len(strategy.blast_radius) - 5} more")
    out.append("")

    out.append(f"Deliberately not tested: {len(strategy.do_not_write)}")
    for skip in strategy.do_not_write[:5]:
        out.append(f"  - {skip.description}  [{skip.reason}] -> {skip.covered_by}")
    out.append("")

    out.append(f"Exit criteria: {len(strategy.exit_criteria)}")
    for criterion in strategy.exit_criteria:
        out.append(f"  - {criterion}")

    if report.issues:
        out.append("")
        out.append(f"Issues ({len(report.issues)}):")
        for issue in report.issues:
            out.append(f"  - {issue}")

    out.append("")
    out.append("CLEAN" if report.is_clean() else "NOT CLEAN - see above")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("strategy", type=Path, help="The strategy JSON to check.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ac", type=Path, help="File holding the numbered acceptance criteria.")
    group.add_argument("--ac-text", help="The acceptance criteria inline.")
    parser.add_argument("--suite", type=Path, default=None,
                        help="The test suite, so placements can be checked against real tc_ids.")
    parser.add_argument("--json", action="store_true", help="Machine-readable output.")
    args = parser.parse_args()

    try:
        strategy = load_strategy(args.strategy)
    except ValidationError as e:
        print(f"The strategy does not match the expected shape ({e.error_count()} error(s)):",
              file=sys.stderr)
        for err in e.errors()[:10]:
            print(f"  {'.'.join(str(p) for p in err['loc'])}: {err['msg']}", file=sys.stderr)
        return 2
    except (OSError, json.JSONDecodeError) as e:
        print(f"Could not read {args.strategy}: {e}", file=sys.stderr)
        return 2

    ac_text = args.ac_text if args.ac_text else args.ac.read_text(encoding="utf-8")
    report = check_strategy(strategy, ac_text, load_suite_ids(args.suite))

    if args.json:
        print(json.dumps({
            "clean": report.is_clean(),
            "assessment_rate": report.assessment_rate,
            "unassessed_ac": report.unassessed_ac,
            "phantom_refs": report.phantom_refs,
            "misquoted": report.misquoted,
            "ranked": report.ranked,
            "automation": report.automation,
            "issues": report.issues,
        }, indent=2))
    else:
        print(render(strategy, report))

    return 0 if report.is_clean() else 1


if __name__ == "__main__":
    raise SystemExit(main())
