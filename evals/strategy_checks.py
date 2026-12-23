"""Deterministic checks on a generated test strategy.

A strategy is prose with opinions in it, which makes it the easiest thing in
this repo to fake convincingly. These checks are the defence, and they are the
same discipline the test-case checks use: every judgement must attach to a real
acceptance criterion, in the ticket's own words.

The strongest check here is `misquoted_criteria`. A model that invents a
requirement usually invents a plausible quote to go with it. Comparing the
quote against the actual AC text catches the invention even when the AC number
is real - which the phantom-reference check alone would miss.

No LLM, no API key, runs in milliseconds.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from evals.coverage import parse_ac_ids
from src.strategy import TestStrategy

# Below this token overlap, a "quote" is not the criterion it claims to quote.
QUOTE_OVERLAP_THRESHOLD = 0.5

# A rationale shorter than this is a label, not a reason.
MIN_RATIONALE_CHARS = 25

# Above this share of placements at e2e, the strategy has defaulted to the most
# expensive level instead of choosing. The prompt warns against it; this
# catches it when the model does it anyway.
E2E_SHARE_WARNING = 0.5

_WORD = re.compile(r"[a-z0-9_]+")
_STOPWORDS = frozenset(
    "a an and are as at be by for from has have in is it its of on or that the "
    "this to was were will with not no any all each every".split()
)


def _tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall((text or "").lower()) if w not in _STOPWORDS}


def ac_lines(acceptance_criteria: str) -> dict[str, str]:
    """Map each AC id to its text, so quotes can be checked against it."""
    lines: dict[str, str] = {}
    current: str | None = None
    for raw in (acceptance_criteria or "").splitlines():
        match = re.match(r"^\s*AC\s*0*(\d+)\s*[:.)\-]\s*(.*)$", raw, re.IGNORECASE)
        if match:
            current = f"AC{int(match.group(1))}"
            lines[current] = match.group(2).strip()
        elif current and raw.strip():
            lines[current] += " " + raw.strip()
    return lines


def quote_overlap(quote: str, criterion: str) -> float:
    """Share of the quote's meaningful words that appear in the criterion."""
    quote_tokens = _tokens(quote)
    if not quote_tokens:
        return 0.0
    return len(quote_tokens & _tokens(criterion)) / len(quote_tokens)


@dataclass
class StrategyReport:
    total_ac: int = 0
    assessed_ac: list[str] = field(default_factory=list)
    unassessed_ac: list[str] = field(default_factory=list)
    phantom_refs: list[str] = field(default_factory=list)
    duplicate_refs: list[str] = field(default_factory=list)
    misquoted: list[str] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    ranked: list[dict] = field(default_factory=list)
    automation: dict = field(default_factory=dict)

    @property
    def assessment_rate(self) -> float:
        if not self.total_ac:
            return 0.0
        return round(100 * len(self.assessed_ac) / self.total_ac, 1)

    def is_clean(self) -> bool:
        return not (
            self.unassessed_ac or self.phantom_refs or self.duplicate_refs
            or self.misquoted or self.issues
        )


def check_strategy(
    strategy: TestStrategy,
    acceptance_criteria: str,
    suite_tc_ids: set[str] | None = None,
) -> StrategyReport:
    report = StrategyReport()
    declared = parse_ac_ids(acceptance_criteria)
    criteria = ac_lines(acceptance_criteria)
    report.total_ac = len(declared)

    # --- every risk attaches to a real criterion, in its own words -----------
    seen: list[str] = []
    for risk in strategy.risks:
        ref = (risk.ac_ref or "").strip().upper().replace(" ", "")
        if not ref:
            report.issues.append("a risk entry cites no AC at all")
            continue
        if ref not in declared:
            report.phantom_refs.append(
                f"{ref} does not exist (the ticket declares {', '.join(declared) or 'none'})"
            )
            continue
        if ref in seen:
            report.duplicate_refs.append(ref)
        seen.append(ref)

        overlap = quote_overlap(risk.quoted_criterion, criteria.get(ref, ""))
        if overlap < QUOTE_OVERLAP_THRESHOLD:
            report.misquoted.append(
                f"{ref}: the quoted text matches only {overlap:.0%} of the real criterion"
            )

    report.assessed_ac = [ac for ac in declared if ac in seen]
    report.unassessed_ac = [ac for ac in declared if ac not in seen]

    # --- rationales must be reasons, not labels -----------------------------
    for risk in strategy.risks:
        for name in ("impact_rationale", "likelihood_rationale", "failure_mode_rationale"):
            value = getattr(risk, name, "") or ""
            if len(value.strip()) < MIN_RATIONALE_CHARS:
                report.issues.append(f"{risk.ac_ref}: {name} is too short to be a reason")

    # --- placements ---------------------------------------------------------
    if strategy.placements:
        for placement in strategy.placements:
            if placement.tc_id and suite_tc_ids is not None and placement.tc_id not in suite_tc_ids:
                report.issues.append(
                    f"placement cites {placement.tc_id}, which is not in the suite"
                )
            if len((placement.level_rationale or "").strip()) < MIN_RATIONALE_CHARS:
                report.issues.append(
                    f"{placement.tc_id or placement.what_it_checks[:30]}: "
                    "level_rationale does not say why that level is sufficient"
                )
        e2e = sum(1 for p in strategy.placements if p.level == "e2e")
        share = e2e / len(strategy.placements)
        if share > E2E_SHARE_WARNING:
            report.issues.append(
                f"{share:.0%} of placements are e2e - the strategy defaulted to the "
                "most expensive level instead of choosing one"
            )
        report.automation = strategy.automation_split()
    else:
        report.issues.append("no placements: the strategy never says where any test belongs")

    # --- blast radius must be questions -------------------------------------
    if not strategy.blast_radius:
        report.issues.append("no blast-radius questions: nothing was asked about the wider system")
    for item in strategy.blast_radius:
        if not (item.question or "").strip().endswith("?"):
            report.issues.append(f"blast radius is an assertion, not a question: {item.question[:60]}")

    # --- skipping must name what covers it instead --------------------------
    for skip in strategy.do_not_write:
        if not (skip.covered_by or "").strip():
            report.issues.append(f"do_not_write '{skip.description[:40]}' names nothing that covers it")

    if not strategy.exit_criteria:
        report.issues.append("no exit criteria: nothing says when testing this feature is done")

    # --- the ranking, computed here and not by the model --------------------
    report.ranked = [
        {
            "rank": rank,
            "ac_ref": risk.ac_ref,
            "score": score,
            "impact": risk.impact,
            "likelihood": risk.likelihood,
            "failure_mode": risk.failure_mode,
        }
        for risk, score, rank in strategy.ranked_risks()
    ]
    return report
