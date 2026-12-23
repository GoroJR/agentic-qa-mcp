"""Mine REAL test coverage from the commit that implemented a ticket.

THE PROBLEM THIS SOLVES

A golden case whose expected_scenarios you wrote yourself grades the generator
against your own opinion. You are the examiner and the syllabus. The generator
can only ever agree with you, and when it disagrees you cannot tell whether it
was wrong or you were.

THE GROUND TRUTH THAT ALREADY EXISTS

For open-source projects, the tests a team actually merged are the tests that
team actually accepted. They went through review. They run in CI. Nobody wrote
them to win an argument about AI. Find the commit that closed the ticket, and
the test files in it are the real answer key.

That gives you three things no reconstruction can:

  1. What a real team tested         - the scenarios they thought were worth it
  2. WHERE they put each test        - real placement data, from a real codebase
  3. What they did NOT test          - the gaps real teams live with

The third is the most interesting and the least discussed. A generator that
produces 25 cases where the team wrote 6 is not necessarily better; it may just
be padding. Now you can see which 6.

HOW IT FINDS THE COMMIT

Apache projects put the Jira key in the commit subject ("FINERACT-2938: ...").
GitHub projects write "Fixes #123" or "Closes #123". Both are greppable in a
local clone, which needs no API token and no rate limit.

    python -m evals.mine_ground_truth FINERACT-2938 --repo /path/to/fineract
    python -m evals.mine_ground_truth '#28910' --repo /path/to/twenty --out mined.json
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------- placement
#
# Where a test file lives says what level it is. These patterns are ordered:
# the first match wins, so put the specific ones first.

LEVEL_PATTERNS: list[tuple[str, str]] = [
    (r"(^|/)(e2e|end-to-end|acceptance)/", "e2e"),
    (r"(playwright|cypress|selenium|webdriver)", "e2e"),
    (r"integration[-_]?tests?/", "integration"),
    (r"(^|/)it/", "integration"),
    (r"\.feature$", "behaviour"),
    (r"(contract|pact|openapi|schema)[-_]?tests?", "contract"),
    (r"(repository|persistence|dao)test", "component"),
    (r"src/test/", "unit"),
    (r"(^|/)tests?/", "unit"),
    (r"[._](test|spec)\.[jt]sx?$", "unit"),
    (r"test_.*\.py$|.*_test\.py$", "unit"),
]

TEST_FILE_HINT = re.compile(
    r"(^|/)(tests?|spec|it|integration[-_]?tests?)/|"
    r"(test|spec|it)s?\.[a-z]+$|"
    r"[._](test|spec)\.[jt]sx?$|"
    r"test_.*\.py$|.*_test\.py$|"
    r"(Test|Tests|IT|Spec)\.(java|kt|scala|cs)$|"
    r"\.feature$",
    re.IGNORECASE,
)

# What a test is called, per language. Names are the closest thing a codebase
# has to a statement of intent.
NAME_PATTERNS: list[re.Pattern] = [
    # Gherkin.
    re.compile(r"^\s*(?:Scenario(?: Outline)?|Example):\s*(.+?)\s*$", re.M),
    # JVM and C#: driven by the ANNOTATION, not the method name. JUnit 5,
    # TestNG, xUnit and NUnit all dropped the "test" prefix convention years
    # ago - matching on the name misses almost every modern Java test, and
    # Java test names are the richest intent statements in any ecosystem
    # ("reversedSavingsTransactionMirrorsTheEntriesStoredForIt").
    re.compile(
        r"@(?:Test|ParameterizedTest|RepeatedTest|TestFactory|Fact|Theory)\b"
        r"(?:\([^)]*\))?"           # @Test(expected = ...) and friends
        r"(?:\s*@\w+(?:\([^)]*\))?)*"  # stacked annotations
        r"\s*(?:public|private|protected|internal|final|static|\s)*"
        r"(?:<[^>]+>\s*)?"           # generic methods
        r"[\w<>\[\].,\s]*?"
        r"\b(\w+)\s*\(",
        re.M,
    ),
    # Python.
    re.compile(r"^\s*(?:async\s+)?def\s+(test_\w+)\s*\(", re.M),
    # JS/TS, including it.each / test.only.
    re.compile(r"""^\s*(?:it|test)(?:\.\w+)?\s*\(\s*['"`](.+?)['"`]""", re.M),
    # Go.
    re.compile(r"^\s*func\s+(Test\w+)\s*\(", re.M),
]


def classify(path: str) -> str:
    lowered = path.lower()
    for pattern, level in LEVEL_PATTERNS:
        if re.search(pattern, lowered):
            return level
    return "unknown"


def looks_like_a_test(path: str) -> bool:
    return bool(TEST_FILE_HINT.search(path))


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()[:300]}")
    return result.stdout


@dataclass
class MinedCommit:
    sha: str
    subject: str
    author_date: str
    in_subject: bool = True
    test_files: list[str] = field(default_factory=list)
    other_files: list[str] = field(default_factory=list)


@dataclass
class GroundTruth:
    ticket: str
    repo: str
    commits: list[MinedCommit] = field(default_factory=list)
    by_level: dict = field(default_factory=dict)
    test_names: dict = field(default_factory=dict)
    body_only: list = field(default_factory=list)

    @property
    def test_file_count(self) -> int:
        return len({f for c in self.commits for f in c.test_files})

    @property
    def named_test_count(self) -> int:
        return sum(len(v) for v in self.test_names.values())


def find_commits(repo: Path, ticket: str, limit: int = 20) -> list[MinedCommit]:
    """Commits whose message mentions the ticket."""
    key = ticket.strip()
    # "#123" needs the hash kept; "FINERACT-2938" is matched as written.
    log = git(repo, "log", f"--grep={re.escape(key)}", "-i", f"-{limit}",
              "--pretty=format:%H%x1f%s%x1f%ad", "--date=short")
    commits: list[MinedCommit] = []
    for line in log.splitlines():
        if not line.strip():
            continue
        sha, subject, date = line.split("\x1f")
        files = git(repo, "show", "--name-only", "--pretty=format:", sha).split()
        # A commit whose BODY mentions the key is usually a neighbour - a
        # related refactor, a revert, a "see also". The implementing commit
        # names the ticket in its subject. Keep both, but say which is which,
        # because a body match can drag in hundreds of unrelated test files.
        commit = MinedCommit(
            sha=sha, subject=subject, author_date=date,
            in_subject=key.lower() in subject.lower(),
        )
        for path in files:
            (commit.test_files if looks_like_a_test(path) else commit.other_files).append(path)
        commits.append(commit)
    return commits


def extract_test_names(repo: Path, sha: str, path: str) -> list[str]:
    """Test names from the file AS IT WAS at that commit."""
    try:
        content = git(repo, "show", f"{sha}:{path}")
    except RuntimeError:
        return []  # deleted in that commit
    names: list[str] = []
    for pattern in NAME_PATTERNS:
        for match in pattern.finditer(content):
            if match.groups():
                name = match.group(1).strip()
                if name and name not in names:
                    names.append(name)
    return names


def mine(repo: Path, ticket: str, limit: int = 20, include_body_matches: bool = False) -> GroundTruth:
    truth = GroundTruth(ticket=ticket, repo=str(repo))
    truth.commits = find_commits(repo, ticket, limit)

    considered = [c for c in truth.commits if c.in_subject or include_body_matches]
    truth.body_only = [c for c in truth.commits if not c.in_subject]

    levels: dict = defaultdict(int)
    for commit in considered:
        for path in commit.test_files:
            levels[classify(path)] += 1
            names = extract_test_names(repo, commit.sha, path)
            if names:
                truth.test_names[path] = names
    truth.by_level = dict(sorted(levels.items(), key=lambda kv: -kv[1]))
    return truth


def render(truth: GroundTruth) -> str:
    out = [f"Ticket: {truth.ticket}", f"Repo:   {truth.repo}", ""]
    if not truth.commits:
        out.append("No commit mentions this ticket in the cloned history.")
        out.append("The clone may be too shallow, or the work may not be merged yet.")
        out.append("Try: git -C <repo> fetch --depth=5000 origin <branch>")
        return "\n".join(out)

    counted = [c for c in truth.commits if c.in_subject]
    out.append(f"Commits naming {truth.ticket} in the subject ({len(counted)}):")
    for commit in counted:
        out.append(f"  {commit.sha[:10]}  {commit.author_date}  {commit.subject[:70]}")
        out.append(f"      {len(commit.test_files)} test file(s), {len(commit.other_files)} other")
    if truth.body_only:
        out.append("")
        out.append(f"Excluded - the key appears only in the body ({len(truth.body_only)}):")
        for commit in truth.body_only:
            out.append(f"  {commit.sha[:10]}  {commit.subject[:66]}")
        out.append("  Pass --include-body-matches to count these too.")
    out.append("")

    out.append("WHERE THE REAL TEAM PUT THEIR TESTS")
    if truth.by_level:
        total = sum(truth.by_level.values())
        for level, count in truth.by_level.items():
            out.append(f"  {level:<12} {count:>3}  ({100*count//total}%)")
    else:
        out.append("  No test files changed. The team shipped this without tests,")
        out.append("  or the tests live in a separate repository.")
    out.append("")

    out.append(f"WHAT THEY ACTUALLY TESTED ({truth.named_test_count} named tests)")
    for path, names in list(truth.test_names.items())[:6]:
        out.append(f"  {path}  [{classify(path)}]")
        for name in names[:10]:
            out.append(f"      - {name}")
        if len(names) > 10:
            out.append(f"      ... and {len(names) - 10} more")
    if len(truth.test_names) > 6:
        out.append(f"  ... and {len(truth.test_names) - 6} more files")
    return "\n".join(out)


def to_golden_skeleton(truth: GroundTruth, acceptance_criteria: str = "") -> dict:
    """A golden case whose scenarios come from the real tests, not from us."""
    scenarios = []
    index = 1
    for path, names in truth.test_names.items():
        level = classify(path)
        for name in names:
            readable = re.sub(r"(?<!^)(?=[A-Z])", " ", name).replace("_", " ").strip()
            scenarios.append({
                "id": f"S{index}",
                "description": readable,
                "source_test": f"{path}::{name}",
                "level": level,
            })
            index += 1
    return {
        "id": f"real_{truth.ticket.lower().replace('-', '_').replace('#', 'issue')}",
        "title": truth.commits[0].subject if truth.commits else truth.ticket,
        "source": (
            f"GROUND TRUTH FROM THE IMPLEMENTING COMMIT. Ticket {truth.ticket} in "
            f"{truth.repo}. expected_scenarios are derived from the test names the "
            "team actually merged, NOT reconstructed by hand - so this case grades "
            "the generator against what real reviewers accepted. "
            f"Commits: {', '.join(c.sha[:10] for c in truth.commits)}. "
            "Read every scenario before use: a test name is a claim about intent, "
            "and some are unclear out of context."
        ),
        "acceptance_criteria": acceptance_criteria or "TODO - paste the ticket's numbered AC here.",
        "required_layers": ["Field", "Combination", "Integration", "Ambiguity"],
        "min_cases": max(len(scenarios), 10),
        "real_placement": truth.by_level,
        "expected_scenarios": scenarios,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ticket", help="Jira key (FINERACT-2938) or GitHub issue (#123)")
    parser.add_argument("--repo", type=Path, required=True, help="Path to a local clone.")
    parser.add_argument("--limit", type=int, default=20, help="Max commits to inspect.")
    parser.add_argument("--include-body-matches", action="store_true",
                        help="Also count commits that mention the ticket only in the body.")
    parser.add_argument("--out", type=Path, default=None, help="Write a golden skeleton here.")
    parser.add_argument("--ac", type=Path, default=None, help="File with the numbered AC.")
    parser.add_argument("--json", action="store_true", help="Machine-readable output.")
    args = parser.parse_args()

    if not (args.repo / ".git").exists():
        print(f"{args.repo} is not a git clone.", file=sys.stderr)
        return 2

    truth = mine(args.repo, args.ticket, args.limit, args.include_body_matches)

    if args.json:
        print(json.dumps({
            "ticket": truth.ticket,
            "commits": [c.sha for c in truth.commits],
            "by_level": truth.by_level,
            "test_files": truth.test_file_count,
            "named_tests": truth.named_test_count,
            "test_names": truth.test_names,
        }, indent=2))
    else:
        print(render(truth))

    if args.out:
        ac = args.ac.read_text(encoding="utf-8") if args.ac else ""
        args.out.write_text(
            json.dumps(to_golden_skeleton(truth, ac), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
        print(f"\nWrote a golden skeleton to {args.out}", file=sys.stderr)
        print("Read every scenario before trusting it.", file=sys.stderr)

    return 0 if truth.commits else 1


if __name__ == "__main__":
    raise SystemExit(main())
