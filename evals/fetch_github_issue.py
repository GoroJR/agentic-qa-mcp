"""
Turn a real GitHub issue into a golden-case skeleton.

Synthetic acceptance criteria flatter a generator: they are tidy, internally
consistent, and nothing like a ticket a human wrote at the end of a refinement
call. Real issues are the upgrade that matters most to this harness.

Usage:
    python -m evals.fetch_github_issue https://github.com/twentyhq/twenty/issues/28910
    python -m evals.fetch_github_issue twentyhq/twenty#28910 --id my_case_name

Writes evals/golden/<id>.json with the issue text normalised and the scenarios
left for you to fill in.

Requires the `gh` CLI, authenticated (`gh auth login`).

WHY THE SCENARIOS ARE LEFT EMPTY
--------------------------------
It is tempting to generate a suite first and write expected_scenarios from it.
Do not. That grades the generator against its own output, and every gap it has
becomes a gap in the golden case too, invisibly. Write the scenarios from the
requirement, before you run the generator, the way you would plan coverage for
a real ticket. The whole value of the harness rests on this one discipline.

A stronger variant, when the project is open source: find the tests the team
actually merged for the feature and write expected_scenarios from those. Then
you are measuring the generator against what working engineers really chose to
test. `evals/golden/real_formbricks_account_settings.json` was built that way.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

GOLDEN_DIR = Path(__file__).parent / "golden"

ISSUE_URL = re.compile(r"github\.com/([^/]+)/([^/]+)/issues/(\d+)")
ISSUE_SHORT = re.compile(r"^([^/\s]+)/([^#\s]+)#(\d+)$")

# A line that already looks like a numbered acceptance criterion:
# "1. ...", "2) ...", "- AC3: ...", "AC 4 - ..."
NUMBERED = re.compile(r"^\s*(?:[-*]\s*)?(?:AC\s*)?(\d+)\s*[.):\-]\s+(.*\S)", re.IGNORECASE)
AC_HEADING = re.compile(r"acceptance\s+criteria", re.IGNORECASE)


def parse_target(target: str) -> tuple[str, str, int]:
    match = ISSUE_URL.search(target) or ISSUE_SHORT.match(target.strip())
    if not match:
        raise SystemExit(
            f"Could not read an issue reference from {target!r}.\n"
            "Use a URL (https://github.com/owner/repo/issues/123) or owner/repo#123."
        )
    owner, repo, number = match.group(1), match.group(2), int(match.group(3))
    return owner, repo.removesuffix(".git"), number


def _gh_json(args: list[str]) -> dict | None:
    try:
        out = subprocess.run(["gh", "api", *args], capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        raise SystemExit("The `gh` CLI is not installed. See https://cli.github.com/")
    if out.returncode != 0:
        return None
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError:
        return None


def fetch_issue(owner: str, repo: str, number: int) -> dict:
    """Read the issue, preferring the direct endpoint and falling back to search."""
    direct = _gh_json([f"repos/{owner}/{repo}/issues/{number}"])
    if direct and direct.get("body") is not None:
        return direct

    # Some environments scope the repos/ endpoint but still allow search.
    found = _gh_json([
        "-X", "GET", "search/issues",
        "-f", f"q=repo:{owner}/{repo} is:issue {number}",
        "-f", "per_page=20",
    ])
    for item in (found or {}).get("items", []):
        if item.get("number") == number:
            return item

    raise SystemExit(
        f"Could not read {owner}/{repo}#{number}. Check `gh auth status`, and that the "
        "repository and issue are visible to you."
    )


def extract_acceptance_criteria(body: str) -> list[str]:
    """Pull the numbered lines under an 'Acceptance criteria' heading, if there is one."""
    lines = body.splitlines()
    start = next((i for i, line in enumerate(lines) if AC_HEADING.search(line)), None)
    if start is None:
        return []

    criteria, seen_any = [], False
    for line in lines[start + 1:]:
        match = NUMBERED.match(line)
        if match:
            criteria.append(match.group(2).strip())
            seen_any = True
            continue
        if seen_any and line.strip() and not line.startswith((" ", "\t")):
            # A new unindented paragraph after the list: the section is over.
            if not line.lstrip().startswith(("-", "*")):
                break
    return criteria


def strip_html_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)


def build_case(owner: str, repo: str, number: int, issue: dict, case_id: str) -> dict:
    body = strip_html_comments(issue.get("body") or "").strip()
    criteria = extract_acceptance_criteria(body)

    if criteria:
        ac_block = "\n".join(f"AC{i}: {text}" for i, text in enumerate(criteria, 1))
        acceptance = f"User Story: {issue['title']}\n\nAcceptance Criteria:\n{ac_block}\n"
        note = ""
    else:
        acceptance = (
            f"User Story: {issue['title']}\n\n"
            "Acceptance Criteria:\n"
            "AC1: TODO - no numbered acceptance criteria found in the issue.\n"
            "AC2: TODO - rewrite the requirement below as numbered AC lines.\n"
            "AC3: TODO - keep the original wording; do not tidy it up.\n\n"
            f"--- original issue body ---\n{body}\n"
        )
        note = " No numbered AC found: the AC lines need writing by hand."

    return {
        "id": case_id,
        "title": issue["title"],
        "source": (
            f"REAL REQUIREMENT. {owner}/{repo} issue #{number}. {issue.get('html_url', '')} "
            f"state={issue.get('state', 'unknown')}.{note} "
            "AC numbering normalised to AC1..ACn so coverage is machine-checkable; wording "
            "otherwise unchanged. expected_scenarios must be written from the requirement "
            "BEFORE generating any suite."
        ),
        "acceptance_criteria": acceptance,
        "required_layers": ["UI", "Field", "Action", "Persistence", "Integration", "Ambiguity"],
        "min_cases": 20,
        "expected_scenarios": [
            {"id": "S1", "description": "TODO - the behaviours a good suite must test. Write these yourself."}
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target", help="Issue URL, or owner/repo#number")
    parser.add_argument("--id", default=None, help="Golden case id (default: real_<repo>_<number>)")
    parser.add_argument("--force", action="store_true", help="Overwrite an existing golden case")
    args = parser.parse_args()

    owner, repo, number = parse_target(args.target)
    case_id = args.id or f"real_{repo.replace('-', '_').replace('.', '_')}_{number}"

    issue = fetch_issue(owner, repo, number)
    case = build_case(owner, repo, number, issue, case_id)

    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    out = GOLDEN_DIR / f"{case_id}.json"
    if out.exists() and not args.force:
        raise SystemExit(f"{out} already exists. Pass --force to overwrite.")
    out.write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    found = len([l for l in case["acceptance_criteria"].splitlines() if l.startswith("AC")])
    print(f"Wrote {out}", file=sys.stderr)
    print(f"  {found} AC line(s) from {owner}/{repo}#{number}", file=sys.stderr)
    print("\nNext:", file=sys.stderr)
    print("  1. Read the AC. Fix anything the parser mangled, keeping the original wording.", file=sys.stderr)
    print("  2. Write expected_scenarios from the requirement - before generating a suite.", file=sys.stderr)
    print("  3. Set required_layers and min_cases to suit the ticket.", file=sys.stderr)
    print("  4. python -m pytest tests/test_golden_set.py", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
