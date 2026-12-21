"""
AC traceability coverage - the metric a QA lead actually asks about.

"You generated 60 test cases" is not an answer. "Every one of the 9 AC lines
has at least one test case that traces to it, and here are the 2 that don't"
is an answer.

This is deterministic: it reads the `ac_ref` field the generator already
populates and matches it against the AC lines in the golden case. No LLM, so
it runs free on every push.

It also catches the failure mode nobody looks for: *phantom traceability* -
a case citing "AC7" when the ticket only has 5 AC lines.
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List

from evals.schemas import MOCKUP_DERIVED, TestSuite

# Matches an AC line in the acceptance criteria text: "AC1:", "AC 2 -", "AC03)".
AC_LINE_PATTERN = re.compile(r"^\s*AC\s*0*(\d+)\s*[:.)\-]", re.IGNORECASE | re.MULTILINE)

# Matches a citation inside a case's ac_ref: "AC1", "AC 2", "AC03".
AC_CITATION_PATTERN = re.compile(r"\bAC\s*0*(\d+)\b", re.IGNORECASE)


def parse_ac_ids(acceptance_criteria: str) -> List[str]:
    """Return the AC ids declared in the AC text, in order, deduplicated."""
    ids: List[str] = []
    for match in AC_LINE_PATTERN.finditer(acceptance_criteria):
        ac_id = f"AC{int(match.group(1))}"
        if ac_id not in ids:
            ids.append(ac_id)
    return ids


def cited_ac_ids(ac_ref: str) -> List[str]:
    """Return the AC ids a single case's ac_ref cites."""
    ids: List[str] = []
    for match in AC_CITATION_PATTERN.finditer(ac_ref or ""):
        ac_id = f"AC{int(match.group(1))}"
        if ac_id not in ids:
            ids.append(ac_id)
    return ids


@dataclass
class CoverageReport:
    """Which AC lines got tested, which did not, and which refs were invented."""

    ac_ids: List[str] = field(default_factory=list)
    covered: Dict[str, List[str]] = field(default_factory=dict)
    uncovered: List[str] = field(default_factory=list)
    mockup_derived: List[str] = field(default_factory=list)
    untraceable: List[str] = field(default_factory=list)
    phantom_refs: Dict[str, List[str]] = field(default_factory=dict)

    @property
    def pct(self) -> float:
        """Percentage of AC lines with at least one tracing test case."""
        if not self.ac_ids:
            return 0.0
        return 100.0 * len(self.covered) / len(self.ac_ids)

    def summary(self) -> str:
        return (
            f"AC coverage {self.pct:.0f}% ({len(self.covered)}/{len(self.ac_ids)}) | "
            f"uncovered: {', '.join(self.uncovered) or 'none'} | "
            f"mockup-derived: {len(self.mockup_derived)} | "
            f"untraceable: {len(self.untraceable)} | "
            f"phantom refs: {len(self.phantom_refs)}"
        )

    def to_dict(self) -> dict:
        return {
            "pct": round(self.pct, 1),
            "ac_ids": self.ac_ids,
            "covered": self.covered,
            "uncovered": self.uncovered,
            "mockup_derived": self.mockup_derived,
            "untraceable": self.untraceable,
            "phantom_refs": self.phantom_refs,
        }


def ac_coverage(acceptance_criteria: str, suite: TestSuite) -> CoverageReport:
    """Trace every test case back to the AC lines it claims to cover."""
    ac_ids = parse_ac_ids(acceptance_criteria)
    known = set(ac_ids)

    report = CoverageReport(ac_ids=ac_ids)
    covered: Dict[str, List[str]] = {}

    for case in suite.test_cases:
        ref = (case.ac_ref or "").strip()
        cited = cited_ac_ids(ref)

        real = [ac_id for ac_id in cited if ac_id in known]
        phantom = [ac_id for ac_id in cited if ac_id not in known]

        for ac_id in real:
            covered.setdefault(ac_id, []).append(case.tc_id)
        if phantom:
            report.phantom_refs[case.tc_id] = phantom

        if ref.lower() == MOCKUP_DERIVED.lower():
            report.mockup_derived.append(case.tc_id)
        elif not cited:
            # Cites no AC id and is not declared mockup-derived: the case may be
            # fine, but nobody can prove what requirement it covers.
            report.untraceable.append(case.tc_id)

    # Keep AC order rather than discovery order, so reports read predictably.
    report.covered = {ac_id: covered[ac_id] for ac_id in ac_ids if ac_id in covered}
    report.uncovered = [ac_id for ac_id in ac_ids if ac_id not in covered]
    return report
