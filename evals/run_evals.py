"""
Eval runner: generate a 9-layer suite for every golden case, then score it.

Usage (from repo root):
    python -m evals.run_evals                         # everything, judge on
    python -m evals.run_evals --no-judge              # deterministic only, free
    python -m evals.run_evals --cases room_search_filters --repeats 3
    python -m evals.run_evals --generator-model claude-haiku-5-5
    python -m evals.run_evals --framework v2 --no-judge   # the 12-layer split

Writes a JSON report to evals/results/ and prints a markdown summary table.

Scoring, in order of trust:
  1. structural issues  - deterministic, free
  2. AC coverage        - deterministic, free, the headline number
  3. layer coverage     - deterministic, free
  4. scenario coverage  - LLM judge, costs money
  5. rubric             - LLM judge, costs money
"""

import argparse
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from pydantic import ValidationError

from evals.checks import missing_layers, structural_issues
from evals.coverage import ac_coverage
from evals.judge import JUDGE_MODEL, JudgeError, judge_suite, scenario_coverage
from evals.schemas import TestSuite
from src.frameworks import FRAMEWORKS, get_framework
from src.test_generator import DEFAULT_MODEL, generate_test_cases_with_usage

GOLDEN_DIR = Path(__file__).parent / "golden"
RESULTS_DIR = Path(__file__).parent / "results"

# USD per 1M tokens (input, output). Deliberately empty: fill these in from the
# current pricing page rather than trusting a number baked into the repo.
# Unknown models report token counts with no cost rather than a wrong cost.
# Imported, not redeclared: this was an empty dict, so cost_usd()
# returned None for every model and no report ever carried a cost.
from evals.pricing import PRICES


def cost_usd(model: str, usage) -> float | None:
    if usage is None or model not in PRICES:
        return None
    price_in, price_out = PRICES[model]
    return (usage.input_tokens * price_in + usage.output_tokens * price_out) / 1_000_000


def load_golden(case_ids: list[str] | None = None) -> list[dict]:
    cases = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(GOLDEN_DIR.glob("*.json"))]
    if not cases:
        raise SystemExit(f"No golden cases found in {GOLDEN_DIR}")
    if case_ids:
        unknown = set(case_ids) - {c["id"] for c in cases}
        if unknown:
            raise SystemExit(f"Unknown golden case(s): {', '.join(sorted(unknown))}")
        cases = [c for c in cases if c["id"] in case_ids]
    return cases


def resolve_framework(golden: dict, cli_framework: str | None) -> str:
    """CLI wins, then the golden case's own pin, then the default.

    A golden case can pin a framework so it is always scored the same way; passing
    --framework overrides that, which is how you compare v1 and v2 on identical input.
    """
    return (cli_framework or golden.get("framework") or "v1").lower()


def run_one(
    golden: dict,
    generator_model: str,
    use_judge: bool,
    judge_model: str,
    framework_id: str | None = None,
) -> dict:
    """Generate and score a single suite. Never raises: failures are recorded."""
    fw_id = resolve_framework(golden, framework_id)
    framework = get_framework(fw_id)
    run: dict = {"case_id": golden["id"], "framework": fw_id}

    try:
        raw, gen_usage = generate_test_cases_with_usage(
            golden["acceptance_criteria"], model=generator_model, framework=fw_id
        )
    except Exception as e:  # generation is the thing under test; record, don't crash
        run["error"] = f"generation failed: {type(e).__name__}: {e}"
        return run

    try:
        suite = TestSuite.from_result(raw)
    except ValidationError as e:
        run["error"] = f"output did not match the suite schema: {e.error_count()} error(s)"
        run["schema_errors"] = [
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()[:10]
        ]
        return run

    issues = structural_issues(suite, framework_id=fw_id)
    coverage = ac_coverage(golden["acceptance_criteria"], suite)
    required = golden.get("required_layers_by_framework", {}).get(fw_id, golden["required_layers"])
    absent_layers = missing_layers(suite, required)

    run.update({
        # The suite itself, so the run can be compared against mined ground
        # truth afterwards. It used to be discarded once the counts were taken,
        # which made every report unanalysable the moment it was written.
        # evals/results/ is gitignored, so this costs nothing in the repository.
        "test_cases": [tc.model_dump() for tc in suite.test_cases],
        "gen_tokens": {"input": gen_usage.input_tokens, "output": gen_usage.output_tokens},
        "gen_cost_usd": cost_usd(generator_model or DEFAULT_MODEL, gen_usage),
        "total_cases": len(suite.test_cases),
        "min_cases": golden["min_cases"],
        "meets_min_cases": len(suite.test_cases) >= golden["min_cases"],
        "layer_counts": suite.layer_counts(fw_id),
        "tier_counts": suite.tier_counts(fw_id),
        "missing_layers": absent_layers,
        "structural_issues": issues,
        "structural_issue_count": len(issues),
        "ac_coverage": coverage.to_dict(),
    })

    if not use_judge:
        return run

    try:
        verdict, usage = judge_suite(golden, suite, model=judge_model)
    except JudgeError as e:
        run["judge_error"] = str(e)
        return run

    run["scenario_coverage"] = scenario_coverage(golden, suite, verdict)
    run["rubric"] = {**verdict.rubric.model_dump(), "mean": round(verdict.rubric.mean(), 2)}
    run["judge_issues"] = verdict.issues
    run["judge_tokens"] = {"input": usage.input_tokens, "output": usage.output_tokens}
    run["judge_cost_usd"] = cost_usd(judge_model, usage)
    return run


def aggregate(runs: list[dict]) -> dict:
    """Collapse repeats of the same case into one row, with spread where it matters."""
    ok = [r for r in runs if "error" not in r]
    if not ok:
        return {"case_id": runs[0]["case_id"], "error": runs[0].get("error", "all runs failed")}

    def values(key, default=0):
        return [r.get(key, default) for r in ok]

    ac_pcts = [r["ac_coverage"]["pct"] for r in ok]
    row = {
        "case_id": ok[0]["case_id"],
        "framework": ok[0].get("framework", "v1"),
        "runs": len(ok),
        "failed_runs": len(runs) - len(ok),
        "cases_mean": round(statistics.mean(values("total_cases")), 1),
        "ac_coverage_mean": round(statistics.mean(ac_pcts), 1),
        "ac_coverage_min": min(ac_pcts),
        "structural_issues_mean": round(statistics.mean(values("structural_issue_count")), 1),
        "uncovered_ac": sorted({ac for r in ok for ac in r["ac_coverage"]["uncovered"]}),
        "missing_layers": sorted({layer for r in ok for layer in r["missing_layers"]}),
        "phantom_ref_runs": sum(1 for r in ok if r["ac_coverage"]["phantom_refs"]),
        "backend_cases_mean": round(
            statistics.mean(r.get("tier_counts", {}).get("Backend", 0) for r in ok), 1
        ),
        "frontend_cases_mean": round(
            statistics.mean(r.get("tier_counts", {}).get("Frontend", 0) for r in ok), 1
        ),
    }

    judged = [r for r in ok if "rubric" in r]
    if judged:
        row["scenario_coverage_mean"] = round(
            statistics.mean(r["scenario_coverage"]["pct"] for r in judged), 1
        )
        row["rubric_mean"] = round(statistics.mean(r["rubric"]["mean"] for r in judged), 2)
        costs = [r["judge_cost_usd"] for r in judged if r.get("judge_cost_usd") is not None]
        if costs:
            row["judge_cost_usd"] = round(sum(costs), 4)
    return row


def markdown_table(rows: list[dict], judged: bool) -> str:
    header = ["case", "fw", "runs", "cases", "front/back", "AC cov %", "min AC %",
              "struct issues", "uncovered AC"]
    if judged:
        header += ["scenario cov %", "rubric"]
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * len(header)) + "|"]

    for row in rows:
        if "error" in row:
            lines.append(f"| {row['case_id']} | - | - | - | - | - | - | {row['error']} | - |")
            continue
        cells = [
            row["case_id"],
            row.get("framework", "v1"),
            str(row["runs"]),
            str(row["cases_mean"]),
            f"{row.get('frontend_cases_mean', 0)}/{row.get('backend_cases_mean', 0)}",
            f"{row['ac_coverage_mean']}",
            f"{row['ac_coverage_min']}",
            str(row["structural_issues_mean"]),
            ", ".join(row["uncovered_ac"]) or "-",
        ]
        if judged:
            cells += [str(row.get("scenario_coverage_mean", "-")), str(row.get("rubric_mean", "-"))]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Score the 9-layer generator against the golden set.")
    parser.add_argument("--cases", nargs="+", help="Golden case ids to run (default: all).")
    parser.add_argument("--repeats", type=int, default=1, help="Runs per case, for variance.")
    parser.add_argument("--generator-model", default=None, help=f"Default: {DEFAULT_MODEL} or CLAUDE_MODEL.")
    parser.add_argument("--judge-model", default=JUDGE_MODEL)
    parser.add_argument(
        "--framework",
        default=None,
        choices=sorted(FRAMEWORKS),
        help="Test design framework. Default: the golden case's own, else v1.",
    )
    parser.add_argument("--no-judge", action="store_true", help="Deterministic checks only. Free.")
    parser.add_argument("--out", default=None, help="Write the JSON report here.")
    args = parser.parse_args()

    load_dotenv()
    golden_cases = load_golden(args.cases)
    use_judge = not args.no_judge

    all_runs: list[dict] = []
    rows: list[dict] = []

    for golden in golden_cases:
        runs = []
        for i in range(args.repeats):
            label = f"{golden['id']} ({i + 1}/{args.repeats})"
            print(f"[evals] generating {label}...", file=sys.stderr, flush=True)
            run = run_one(
                golden, args.generator_model, use_judge, args.judge_model, args.framework
            )
            run["repeat"] = i + 1
            if "error" in run:
                print(f"[evals]   FAILED: {run['error']}", file=sys.stderr)
            else:
                tiers = run.get("tier_counts", {})
                print(
                    f"[evals]   {run['total_cases']} cases "
                    f"({tiers.get('Frontend', 0)} frontend / {tiers.get('Backend', 0)} backend), "
                    f"AC {run['ac_coverage']['pct']}%, "
                    f"{run['structural_issue_count']} structural issue(s)",
                    file=sys.stderr,
                )
            runs.append(run)
        all_runs.extend(runs)
        rows.append(aggregate(runs))

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generator_model": args.generator_model or DEFAULT_MODEL,
        "framework": args.framework or "per golden case (default v1)",
        "judge_model": args.judge_model if use_judge else None,
        "repeats": args.repeats,
        "summary": rows,
        "runs": all_runs,
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out_path = Path(args.out) if args.out else RESULTS_DIR / f"evals-{stamp}.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n" + markdown_table(rows, judged=use_judge))
    print(f"\nReport: {out_path}", file=sys.stderr)

    # Non-zero exit if any case failed outright, so this can gate a pipeline.
    return 1 if any("error" in row for row in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
