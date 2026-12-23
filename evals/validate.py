"""
Validate one generated suite against its acceptance criteria. Free, instant, local.

The golden-set harness answers "is the generator good?". This answers the
question you actually have in front of you most days: **is THIS suite, for THIS
ticket, fit to send?** No golden case, no API key, no cost - it reads the JSON
the generator produced and the AC it came from, and tells you what is wrong.

Usage:
    python -m evals.validate output/PROJ-123.json --ac ticket.txt
    python -m evals.validate output/PROJ-123.json --ac ticket.txt --framework v2
    cat suite.json | python -m evals.validate - --ac ticket.txt
    python -m evals.validate output/PROJ-123.json --ac ticket.txt --json

Exit code is 0 when the suite is clean, 1 when anything is wrong, so it can gate
a script or a pipeline.

For the AC to be checkable the lines must be numbered AC1, AC2, ... If they are
not, coverage is reported as unknown rather than as zero - an unnumbered ticket
is a traceability problem, not a coverage failure, and the two deserve different
answers.
"""

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from evals.checks import missing_layers, structural_issues
from evals.coverage import ac_coverage, parse_ac_ids
from evals.schemas import TestSuite
from src.frameworks import FRAMEWORKS, get_framework


def load_suite(path: str) -> dict:
    raw = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    data = json.loads(raw)
    # Accept either {"test_cases": [...]} or a bare list of cases.
    return {"test_cases": data} if isinstance(data, list) else data


def build_report(suite: TestSuite, ac_text: str, framework_id: str, required_layers: list[str]) -> dict:
    framework = get_framework(framework_id)
    issues = structural_issues(suite, framework_id=framework_id)
    ac_ids = parse_ac_ids(ac_text)
    coverage = ac_coverage(ac_text, suite) if ac_ids else None

    return {
        "framework": framework.id,
        "total_cases": len(suite.test_cases),
        "layer_counts": suite.layer_counts(framework_id),
        "tier_counts": suite.tier_counts(framework_id),
        "missing_layers": missing_layers(suite, required_layers or list(framework.layer_names)),
        "structural_issues": issues,
        "ac_numbered": bool(ac_ids),
        "ac_coverage": coverage.to_dict() if coverage else None,
    }


def render(report: dict) -> str:
    lines: list[str] = []
    fw = get_framework(report["framework"])
    tiers = report["tier_counts"]

    lines.append(f"Suite: {report['total_cases']} cases | framework {fw.id} ({fw.title})")
    lines.append(
        f"Tiers: {tiers.get('Frontend', 0)} frontend | {tiers.get('Backend', 0)} backend"
        f" | {tiers.get('Cross', 0)} cross"
    )

    cov = report["ac_coverage"]
    if cov is None:
        lines.append(
            "AC coverage: UNKNOWN - the acceptance criteria have no AC1/AC2 numbering, "
            "so nothing can be traced. Number the AC lines and run this again."
        )
    else:
        lines.append(
            f"AC coverage: {cov['pct']}% ({len(cov['covered'])}/{len(cov['ac_ids'])})"
        )
        if cov["uncovered"]:
            lines.append(f"  Uncovered AC:   {', '.join(cov['uncovered'])}")
        if cov["phantom_refs"]:
            pairs = ", ".join(f"{k} cites {'/'.join(v)}" for k, v in cov["phantom_refs"].items())
            lines.append(f"  Invented refs:  {pairs}")
        if cov["untraceable"]:
            shown = ", ".join(cov["untraceable"][:8])
            more = f" (+{len(cov['untraceable']) - 8} more)" if len(cov["untraceable"]) > 8 else ""
            lines.append(f"  No AC cited:    {shown}{more}")

    if report["missing_layers"]:
        lines.append(f"Layers with no cases: {', '.join(report['missing_layers'])}")

    nonempty = {k: v for k, v in report["layer_counts"].items() if v}
    if nonempty:
        lines.append("Layers: " + " | ".join(f"{k} {v}" for k, v in nonempty.items()))

    issues = report["structural_issues"]
    if issues:
        lines.append(f"\nStructural issues ({len(issues)}):")
        lines.extend(f"  - {issue}" for issue in issues[:40])
        if len(issues) > 40:
            lines.append(f"  ... and {len(issues) - 40} more")
    else:
        lines.append("\nStructural issues: none")

    return "\n".join(lines)


def is_clean(report: dict) -> bool:
    cov = report["ac_coverage"]
    return (
        not report["structural_issues"]
        and not report["missing_layers"]
        and cov is not None
        and not cov["uncovered"]
        and not cov["phantom_refs"]
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("suite", help="Generated suite JSON, or - for stdin")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ac", help="File holding the acceptance criteria")
    group.add_argument("--ac-text", help="Acceptance criteria as a string")
    parser.add_argument("--framework", default=None, choices=sorted(FRAMEWORKS),
                        help="Framework the suite was generated with. Default: v1.")
    parser.add_argument("--require-layers", nargs="*", default=None,
                        help="Layers that must have at least one case. Default: all of them.")
    parser.add_argument("--json", action="store_true", help="Emit the report as JSON")
    args = parser.parse_args()

    try:
        raw_suite = load_suite(args.suite)
    except (OSError, json.JSONDecodeError) as e:
        print(f"Could not read the suite: {e}", file=sys.stderr)
        return 2

    try:
        suite = TestSuite.from_result(raw_suite)
    except ValidationError as e:
        print(f"The suite does not match the expected shape ({e.error_count()} error(s)):",
              file=sys.stderr)
        for err in e.errors()[:10]:
            print(f"  {'.'.join(str(p) for p in err['loc'])}: {err['msg']}", file=sys.stderr)
        return 2

    ac_text = args.ac_text if args.ac_text is not None else Path(args.ac).read_text(encoding="utf-8")

    report = build_report(suite, ac_text, args.framework or "v1", args.require_layers)

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(render(report))

    return 0 if is_clean(report) else 1


if __name__ == "__main__":
    raise SystemExit(main())
