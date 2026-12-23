"""
Turn a real public Jira issue into a golden-case skeleton.

GitHub issues are easy to reach but they are not Jira, and the tool this repo
builds reads Jira. Apache runs a large public Jira with real stories written by
working engineers - acceptance criteria included, and messier than anything you
would invent. Other projects (Hyperledger, MongoDB, Sonatype) run public Jira too.

Usage:
    python -m evals.fetch_jira_issue https://issues.apache.org/jira/browse/FINERACT-3568
    python -m evals.fetch_jira_issue FINERACT-3568            # defaults to Apache
    python -m evals.fetch_jira_issue PROJ-1 --base https://jira.example.com

No authentication: this reads the anonymous REST API, so it works only for
publicly visible issues.

Read `evals/fetch_github_issue.py` for why `expected_scenarios` is deliberately
left as a TODO. The short version: writing them from generated output grades the
generator against itself.
"""

import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

GOLDEN_DIR = Path(__file__).parent / "golden"

DEFAULT_BASE = "https://issues.apache.org/jira"

BROWSE_URL = re.compile(r"(https?://[^/]+(?:/[^/]+)*?)/browse/([A-Z][A-Z0-9_]*-\d+)", re.IGNORECASE)
ISSUE_KEY = re.compile(r"^[A-Z][A-Z0-9_]*-\d+$")

AC_HEADING = re.compile(r"acceptance\s+criteria", re.IGNORECASE)
# Jira wiki bullets: " * item", "- item", "# item", and numbered "1. item".
BULLET = re.compile(r"^\s*(?:[*#-]+|\d+[.)])\s+(.*\S)")
# A wiki heading: "h2. Something"
HEADING = re.compile(r"^\s*h[1-6]\.\s*(.*)$", re.IGNORECASE)


def parse_target(target: str, base: str | None) -> tuple[str, str]:
    """Return (base_url, issue_key) from a browse URL or a bare key."""
    match = BROWSE_URL.search(target)
    if match:
        return match.group(1).rstrip("/"), match.group(2).upper()

    key = target.strip().upper()
    if ISSUE_KEY.match(key):
        return (base or DEFAULT_BASE).rstrip("/"), key

    raise SystemExit(
        f"Could not read an issue reference from {target!r}.\n"
        "Use a browse URL (https://issues.apache.org/jira/browse/FINERACT-3568) "
        "or a bare key (FINERACT-3568)."
    )


def fetch_issue(base: str, key: str) -> dict:
    fields = "key,summary,description,issuetype,status,project"
    url = f"{base}/rest/api/2/issue/{urllib.parse.quote(key)}?fields={fields}"
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise SystemExit(f"{key} not found at {base}, or it is not publicly visible.")
        raise SystemExit(f"Jira returned HTTP {e.code} for {key}.")
    except urllib.error.URLError as e:
        raise SystemExit(
            f"Could not reach {base}: {e.reason}. "
            "In a restricted network the host may need to be allowed first."
        )


def flatten_wiki(text: str) -> str:
    """Turn the Jira wiki subset these descriptions use into plain text.

    The generator reads this as the ticket body, so the goal is readable prose,
    not a faithful renderer. Keep the author's wording: the awkwardness of a real
    ticket is the thing worth testing against.
    """
    if not text:
        return ""

    # {{monospace}} and the {{{}escaped{}}} form Jira emits around adjacent markup.
    text = text.replace("{{{}", "{{").replace("{}}}", "}}")
    text = re.sub(r"\{\{(.+?)\}\}", r"\1", text, flags=re.DOTALL)
    # {code}/{noformat} fences: keep the contents, drop the fence.
    text = re.sub(r"\{(?:code|noformat)(?::[^}]*)?\}", "", text)
    # *bold*, _italic_, +underline+ around a short run of words.
    text = re.sub(r"(?<![\w*])\*([^*\n]{1,120})\*(?![\w*])", r"\1", text)
    text = re.sub(r"(?<![\w_])_([^_\n]{1,120})_(?![\w_])", r"\1", text)
    # [text|url] and [url]
    text = re.sub(r"\[([^\]|]+)\|[^\]]+\]", r"\1", text)
    # h2. Heading -> Heading:
    text = "\n".join(
        f"{HEADING.match(line).group(1).strip()}:" if HEADING.match(line) else line
        for line in text.splitlines()
    )
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def extract_acceptance_criteria(text: str) -> list[str]:
    """Pull the bullet lines under an 'Acceptance criteria' heading."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if AC_HEADING.search(line)), None)
    if start is None:
        return []

    criteria: list[str] = []
    for line in lines[start + 1:]:
        match = BULLET.match(line)
        if match:
            criteria.append(" ".join(match.group(1).split()))
            continue
        if criteria and line.strip():
            # A following heading, or prose after the list, ends the section.
            if HEADING.match(line) or not line.startswith((" ", "\t")):
                break
    return criteria


def build_case(base: str, key: str, issue: dict, case_id: str) -> dict:
    fields = issue["fields"]
    summary = fields["summary"].strip()
    body = flatten_wiki(fields.get("description") or "")
    criteria = extract_acceptance_criteria(body)

    if criteria:
        ac_block = "\n".join(f"AC{i}: {text}" for i, text in enumerate(criteria, 1))
        # Keep everything before the AC section as context: the user story and background
        # are often where the real intent lives.
        head = body
        idx = next((i for i, l in enumerate(body.splitlines()) if AC_HEADING.search(l)), None)
        if idx is not None:
            head = "\n".join(body.splitlines()[:idx]).strip()
        acceptance = f"{head}\n\nAcceptance Criteria:\n{ac_block}\n".lstrip()
        note = ""
    else:
        acceptance = (
            f"User Story: {summary}\n\n"
            "Acceptance Criteria:\n"
            "AC1: TODO - no bulleted acceptance criteria found in the issue.\n"
            "AC2: TODO - rewrite the description below as numbered AC lines.\n"
            "AC3: TODO - keep the original wording; do not tidy it up.\n\n"
            f"--- original description ---\n{body}\n"
        )
        note = " No AC bullets found: the AC lines need writing by hand."

    return {
        "id": case_id,
        "title": summary,
        "source": (
            f"REAL REQUIREMENT, REAL JIRA. {key} - "
            f"type '{fields['issuetype']['name']}', status '{fields['status']['name']}'. "
            f"{base}/browse/{key}.{note} "
            "AC numbering added so coverage is machine-checkable and Jira wiki markup "
            "flattened; wording otherwise unchanged. expected_scenarios must be written "
            "from the requirement BEFORE generating any suite."
        ),
        "acceptance_criteria": acceptance,
        "required_layers": ["Field", "Combination", "Integration", "Ambiguity"],
        "min_cases": 18,
        "expected_scenarios": [
            {"id": "S1", "description": "TODO - the behaviours a good suite must test. Write these yourself."}
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("target", help="Jira browse URL, or a bare issue key")
    parser.add_argument("--base", default=None, help=f"Jira base URL (default: {DEFAULT_BASE})")
    parser.add_argument("--id", default=None, help="Golden case id")
    parser.add_argument("--force", action="store_true", help="Overwrite an existing golden case")
    args = parser.parse_args()

    base, key = parse_target(args.target, args.base)
    case_id = args.id or f"real_{key.lower().replace('-', '_')}"

    issue = fetch_issue(base, key)
    case = build_case(base, key, issue, case_id)

    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    out = GOLDEN_DIR / f"{case_id}.json"
    if out.exists() and not args.force:
        raise SystemExit(f"{out} already exists. Pass --force to overwrite.")
    out.write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    found = sum(1 for l in case["acceptance_criteria"].splitlines() if l.startswith("AC"))
    print(f"Wrote {out}", file=sys.stderr)
    print(f"  {found} AC line(s) from {key}", file=sys.stderr)
    print("\nNext:", file=sys.stderr)
    print("  1. Read the AC. Fix anything the flattener mangled, keeping the wording.", file=sys.stderr)
    print("  2. Write expected_scenarios from the requirement - before generating a suite.", file=sys.stderr)
    print("  3. Set required_layers (and required_layers_by_framework) and min_cases.", file=sys.stderr)
    print("  4. python -m pytest tests/test_golden_set.py", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
