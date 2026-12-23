"""Compare a generated suite against what a real team actually merged.

THE THREE LISTS

    BOTH            the team tested it and the generator found it
    GENERATOR ONLY  the generator found it and the team did not
    TEAM ONLY       the team tested it and the generator missed it

Resist picking a winner from the counts. Each list means something different
and none of them is a score:

  - TEAM ONLY is the most valuable output here. Those scenarios came from
    people who knew the system. Every entry is a concrete thing the generator
    did not think of.

  - GENERATOR ONLY is NOT automatically padding, and this is the finding that
    surprises people. On the Formbricks case, six of nine acceptance criteria
    have no landed test at all - so a generator that writes tests for the
    read-only gate and the error toast is not inventing work, it is covering a
    real gap the team shipped with. Judge each entry against the AC, not
    against the team's output.

  - BOTH is the least interesting list and the one people quote.

MATCHING IS DETERMINISTIC FIRST

A generated case and a real test describe the same behaviour in different
words: "Verify read-only user cannot change status" against
"gatesStatusChangeForReadOnlyRole". Token overlap after stopword removal
settles the clear cases for free. Only the uncertain middle is worth paying a
judge for, and the report marks that band explicitly instead of hiding it
inside a number.

    python -m evals.compare_to_ground_truth --golden real_formbricks_survey_status_menu
    python -m evals.compare_to_ground_truth --golden real_fineract_... --suite out.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"

# Above this, the same behaviour. Below LIKELY, different behaviour. Between
# them is the band a human or a judge should read - it is reported, not guessed.
MATCH_CONFIDENT = 0.55
MATCH_LIKELY = 0.30

STOPWORDS = frozenset("""
a an the and or but if then when while of in on at to for with by from as is
are was were be been being do does did doing have has had having it its this
that these those user users should must can will shall not no able verify check
ensure confirm test tests testing case cases given expect expects expected
correctly properly successfully value values
""".split())

CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def tokens(text: str) -> set[str]:
    spaced = CAMEL.sub(" ", text or "")
    words = re.findall(r"[a-z0-9]+", spaced.lower())
    return {w for w in words if w not in STOPWORDS and len(w) > 2}


def overlap(left: str, right: str) -> float:
    """Share of the smaller token set that the two descriptions have in common.

    Deliberately not Jaccard: a terse real test name ("rejectsDifferentCurrency")
    and a verbose generated case describing the same check should score high,
    and Jaccard punishes the length difference rather than the meaning.
    """
    a, b = tokens(left), tokens(right)
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


RESULTS_DIR = Path(__file__).resolve().parent / "results"


def suite_from_report(report_arg: str, golden_id: str, framework: str | None):
    """Pull a generated suite straight out of an evals report.

    run_evals writes a report, not a bare suite, so asking a user to point
    --suite at it was wrong. 'latest' picks the newest report in
    evals/results/, which is almost always the one they just produced.
    """
    if report_arg == "latest":
        reports = sorted(RESULTS_DIR.glob("evals-*.json"))
        if not reports:
            print(f"No reports in {RESULTS_DIR}. Run the evals first.", file=sys.stderr)
            return None
        report_path = reports[-1]
        print(f"Using {report_path.name}", file=sys.stderr)
    else:
        report_path = Path(report_arg)
        if not report_path.exists():
            print(f"No such report: {report_path}", file=sys.stderr)
            return None

    report = json.loads(report_path.read_text(encoding="utf-8"))
    runs = [r for r in report.get("runs", []) if r.get("case_id") == golden_id]
    if not runs:
        seen = sorted({r.get("case_id", "?") for r in report.get("runs", [])})
        print(f"{report_path.name} holds no run for '{golden_id}'. It has: {', '.join(seen)}",
              file=sys.stderr)
        return None

    if framework:
        narrowed = [r for r in runs if r.get("framework") == framework]
        if not narrowed:
            frameworks = sorted({r.get("framework", "?") for r in runs})
            print(f"No '{framework}' run for {golden_id}. Present: {', '.join(frameworks)}",
                  file=sys.stderr)
            return None
        runs = narrowed

    run = runs[0]
    if "error" in run:
        print(f"That run failed and produced no suite: {run['error']}", file=sys.stderr)
        return None
    cases = run.get("test_cases")
    if not cases:
        print("That run has no test_cases. It predates them being kept - "
              "re-run the evals to get a comparable report.", file=sys.stderr)
        return None
    if len(runs) > 1:
        print(f"{len(runs)} runs matched; comparing the first "
              f"(framework {run.get('framework', '?')}).", file=sys.stderr)
    return {"test_cases": cases}


@dataclass
class Match:
    generated: str
    expected: str
    score: float
    gen_id: str = ""
    exp_id: str = ""

    @property
    def confident(self) -> bool:
        return self.score >= MATCH_CONFIDENT


@dataclass
class Comparison:
    golden_id: str
    both: list[Match] = field(default_factory=list)
    uncertain: list[Match] = field(default_factory=list)
    generator_only: list[tuple[str, str]] = field(default_factory=list)
    team_only: list[tuple[str, str]] = field(default_factory=list)
    ac_total: list[str] = field(default_factory=list)
    ac_covered_by_team: set = field(default_factory=set)
    ac_covered_by_generator: set = field(default_factory=set)
    real_placement: dict = field(default_factory=dict)
    generated_placement: dict = field(default_factory=dict)
    provenance_note: str = ""
    suite_given: bool = True


def case_text(case: dict) -> str:
    """One description per generated test case, however the suite spells it."""
    for key in ("description", "title", "scenario", "name", "summary"):
        if case.get(key):
            return str(case[key])
    return ""


def compare(golden: dict, suite: dict | None) -> Comparison:
    result = Comparison(golden_id=golden.get("id", "?"), suite_given=suite is not None)

    expected = golden.get("expected_scenarios", [])
    result.real_placement = golden.get("real_placement", {})

    source = golden.get("source", "")
    if "Generated by" in source or "pipeline" in source.lower():
        result.provenance_note = (
            "This case's tests were AI-written and human-merged. A result here "
            "says what survives review, not what an expert writes unaided."
        )

    # Acceptance criteria the TEAM covered, from each scenario's own ac_ref.
    result.ac_total = re.findall(r"^(AC\d+)\s*:", golden.get("acceptance_criteria", ""), re.M)
    for scenario in expected:
        if scenario.get("ac_ref"):
            result.ac_covered_by_team.add(scenario["ac_ref"])

    if suite is None:
        return result

    cases = suite.get("test_cases", suite if isinstance(suite, list) else [])
    for case in cases:
        if case.get("ac_ref"):
            result.ac_covered_by_generator.add(case["ac_ref"])
        level = case.get("level") or case.get("layer")
        if level:
            result.generated_placement[level] = result.generated_placement.get(level, 0) + 1

    # Greedy best-match, each side used once. Good enough at these sizes and,
    # unlike a threshold sweep, it cannot report the same real test as covered
    # by three different generated cases.
    # Pair by POSITION, not by text. Two generated cases worded identically are
    # still two cases: keying on the description collapsed them, and the
    # duplicates then fell out of both the matched and the unmatched lists.
    pairs: list[tuple[float, int, int, Match]] = []
    for gi, case in enumerate(cases):
        gen = case_text(case)
        for ei, scenario in enumerate(expected):
            exp = scenario.get("description", "")
            pairs.append((
                overlap(gen, exp), gi, ei,
                Match(generated=gen, expected=exp, score=overlap(gen, exp),
                      gen_id=case.get("tc_id", f"#{gi}"),
                      exp_id=scenario.get("id", f"#{ei}")),
            ))
    # Highest score first; ties broken by position so the result is stable.
    pairs.sort(key=lambda p: (-p[0], p[1], p[2]))

    used_gen: set[int] = set()
    used_exp: set[int] = set()
    for score, gi, ei, match in pairs:
        if score < MATCH_LIKELY:
            break
        if gi in used_gen or ei in used_exp:
            continue
        used_gen.add(gi)
        used_exp.add(ei)
        (result.both if match.confident else result.uncertain).append(match)

    for gi, case in enumerate(cases):
        text = case_text(case)
        if text and gi not in used_gen:
            result.generator_only.append((case.get("tc_id", f"#{gi}"), text))
    for ei, scenario in enumerate(expected):
        text = scenario.get("description", "")
        if text and ei not in used_exp:
            result.team_only.append((scenario.get("id", f"#{ei}"), text))

    return result


def render(result: Comparison, golden: dict) -> str:
    out = [f"GROUND TRUTH COMPARISON - {result.golden_id}", ""]

    if result.provenance_note:
        out += ["PROVENANCE", f"  {result.provenance_note}", ""]

    # --- what the team covered, which needs no generated suite at all
    uncovered = [ac for ac in result.ac_total if ac not in result.ac_covered_by_team]
    out.append("WHAT THE REAL TEAM COVERED")
    out.append(f"  Acceptance criteria:        {len(result.ac_total)}")
    out.append(f"  Criteria with a landed test: {len(result.ac_covered_by_team)}"
               f"  ({100 * len(result.ac_covered_by_team) // max(len(result.ac_total), 1)}%)")
    if uncovered:
        out.append(f"  NO automated test:          {', '.join(uncovered)}")
    if result.real_placement:
        total = sum(result.real_placement.values())
        levels = "  ".join(f"{k} {100 * v // total}%" for k, v in result.real_placement.items())
        out.append(f"  Where their tests live:     {levels}")

    phantom = golden.get("what_the_pr_claimed_but_did_not_deliver")
    if phantom:
        out += ["", "  CLAIMED BUT NOT DELIVERED", f"    {phantom['path']}",
                f"    ticked in the PR: {phantom.get('checked_in_pr')}"]
    out.append("")

    if not result.suite_given:
        out += [
            "No generated suite given, so the three lists are not computed.",
            "This is the baseline the generator has to be measured against.",
            "",
            "  python -m evals.compare_to_ground_truth \\",
            f"      --golden {result.golden_id} --suite your_output.json",
        ]
        return "\n".join(out)

    out.append(f"BOTH - the team tested it and the generator found it ({len(result.both)})")
    for match in result.both:
        out.append(f"  {match.exp_id:>4} ~ {match.gen_id:<6} {match.score:.2f}  {match.expected[:62]}")
    out.append("")

    if result.uncertain:
        out.append(f"UNCERTAIN - read these yourself ({len(result.uncertain)})")
        for match in result.uncertain:
            out.append(f"  {match.exp_id:>4} ? {match.gen_id:<6} {match.score:.2f}")
            out.append(f"        team: {match.expected[:66]}")
            out.append(f"        gen:  {match.generated[:66]}")
        out.append("")

    out.append(f"TEAM ONLY - the generator missed it ({len(result.team_only)})")
    out.append("  The most valuable list. These came from people who knew the system.")
    for scenario_id, text in result.team_only:
        out.append(f"  {scenario_id:>4}  {text[:70]}")
    out.append("")

    out.append(f"GENERATOR ONLY - judge each one ({len(result.generator_only)})")
    if uncovered:
        out.append(f"  NOT automatically padding: {', '.join(uncovered)} have no team test,")
        out.append("  so a case covering those is filling a real gap, not inventing work.")
    for tc_id, text in result.generator_only:
        out.append(f"  {tc_id:>6}  {text[:70]}")
    out.append("")

    if result.generated_placement and result.real_placement:
        out.append("PLACEMENT - recommended against what was merged")
        keys = sorted(set(result.generated_placement) | set(result.real_placement))
        gen_total = sum(result.generated_placement.values()) or 1
        real_total = sum(result.real_placement.values()) or 1
        out.append(f"  {'level':<14}{'generated':>10}{'real':>8}")
        for key in keys:
            g = 100 * result.generated_placement.get(key, 0) // gen_total
            r = 100 * result.real_placement.get(key, 0) // real_total
            out.append(f"  {key:<14}{g:>9}%{r:>7}%")

    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--golden", required=True, help="Golden case id in evals/golden/.")
    parser.add_argument("--suite", type=Path, default=None, help="A generated suite JSON.")
    parser.add_argument("--report", default=None,
                        help="An evals report from evals/results/, or 'latest'.")
    parser.add_argument("--framework", default=None,
                        help="With --report, which framework's run to compare.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    path = GOLDEN_DIR / f"{args.golden}.json"
    if not path.exists():
        print(f"No golden case '{args.golden}'. Available:", file=sys.stderr)
        for name in sorted(p.stem for p in GOLDEN_DIR.glob("*.json")):
            print(f"  {name}", file=sys.stderr)
        return 2

    golden = json.loads(path.read_text(encoding="utf-8"))
    suite = None
    if args.suite:
        data = json.loads(args.suite.read_text(encoding="utf-8"))
        suite = data if isinstance(data, dict) else {"test_cases": data}
    elif args.report:
        suite = suite_from_report(args.report, args.golden, args.framework)
        if suite is None:
            return 2

    result = compare(golden, suite)

    if args.json:
        print(json.dumps({
            "golden": result.golden_id,
            "both": [{"exp": m.exp_id, "gen": m.gen_id, "score": round(m.score, 3)} for m in result.both],
            "uncertain": [{"exp": m.exp_id, "gen": m.gen_id, "score": round(m.score, 3)} for m in result.uncertain],
            "team_only": result.team_only,
            "generator_only": result.generator_only,
            "ac_total": result.ac_total,
            "ac_covered_by_team": sorted(result.ac_covered_by_team),
            "real_placement": result.real_placement,
            "generated_placement": result.generated_placement,
        }, indent=2))
    else:
        print(render(result, golden))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
