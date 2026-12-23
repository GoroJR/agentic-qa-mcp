---
name: generator-evals
description: "Run and interpret the eval harness that scores this repo's 9-layer test generator: deterministic structural checks, AC traceability coverage, and an optional LLM judge over a golden set. Use this whenever someone changes the generation prompt, swaps the model, or asks whether the generator got better or worse; whenever they ask how good the output is, how to measure it, or what the coverage number is; and before claiming any improvement to the generator."
---

# Generator evals

The generator makes a claim: 40-90 test cases, every AC line covered, ambiguity flagged rather than guessed. This harness is what turns that from a sentence in a README into a number you can defend in an interview or a client meeting.

## The rule this exists to enforce

**Never claim the generator improved without a before and after.** Prompt changes are seductive: a new instruction reads better, the one output you eyeball looks better, and the change ships. Then AC coverage quietly drops four points because the model spent its attention elsewhere. Run the harness before the change, run it after, compare. If you did not measure it, say "I changed the prompt" rather than "I improved the prompt".

## Two different questions

**"Is this suite fit to send?"** - one suite, one ticket, right now:

```bash
python -m evals.validate output/PROJ-123.json --ac ticket.txt --framework v2
```

Free, instant, no golden case. Structural issues, AC coverage, the frontend/backend
split, and a non-zero exit when anything is wrong. This is the one to reach for after
generating a suite for a real ticket.

**"Is the generator good?"** - the golden set, below.

## Frameworks

`v1` (9 layers) is the default and its prompt is snapshot-tested, so results stay
comparable over time. `v2` splits frontend from backend across 12 layers, with its own
Authorization, ServerValidation, DataIntegrity and SideEffects layers.

Scoring the same golden case under both is the honest way to decide whether the split
earns its extra cases:

```bash
python -m evals.run_evals --cases real_formbricks_account_settings --framework v1 --no-judge
python -m evals.run_evals --cases real_formbricks_account_settings --framework v2 --no-judge
```

Compare AC coverage and the backend case count. If v2 produces more backend cases but
the same AC coverage, it is finding depth v1 missed. If it produces more of everything
and covers no more AC lines, it is padding.

## Running it

```bash
# Free, no API key, seconds — structural checks and AC coverage only
python -m evals.run_evals --no-judge

# Full run including the LLM judge (costs money)
python -m evals.run_evals

# One case, three times, to see variance rather than one lucky sample
python -m evals.run_evals --cases cancellation_policy_conflict --repeats 3

# Compare models
python -m evals.run_evals --generator-model claude-haiku-5-5 --no-judge
```

Reports land in `evals/results/` as timestamped JSON. The markdown table goes to stdout; progress goes to stderr, so `> report.md` captures the table cleanly.

## What each score means, and how much to trust it

In descending order of trust:

**Structural issues** (deterministic, free). Broken ids, unknown layers, one-step "tests", ambiguity flagged with no explanation, duplicate padding. These are facts. A non-zero count is a bug, full stop.

**AC coverage** (deterministic, free). The percentage of numbered AC lines with at least one case tracing to them. This is the headline number — the one a QA lead asks for. It also reports **phantom refs**: cases citing an AC line that does not exist, which is the generator inventing traceability. A phantom ref is more serious than a coverage miss, because it is a suite lying about itself.

Note the limit: AC coverage proves a case *points at* a requirement, not that the case would catch a regression. It is a floor, not a ceiling. Do not quote it as if it means the feature is tested.

**Layer coverage** (deterministic, free). Which required layers produced nothing. A missing Integration layer on a ticket full of API behaviour is a real gap.

**Scenario coverage** (LLM judge, costs money). Whether each expected scenario in the golden case was genuinely tested. This one goes beyond pointing-at and into would-it-catch-a-failure. The harness scores it against the golden scenario ids rather than trusting the judge's own tally, and a scenario the judge forgot counts as uncovered — the judge forgetting is not evidence of coverage.

**Rubric** (LLM judge, costs money). Specificity, correctness, non-duplication, layer fidelity, each 1-5. Treat these as directional. A move from 3.2 to 3.4 on one run is noise; use `--repeats` before believing a rubric change.

## The golden set

Three cases in `evals/golden/`, each with numbered AC, required layers, a minimum case count, and the scenarios a good suite must cover.

`cancellation_policy_conflict` is the one to watch. AC3 and AC5 contradict each other deliberately — the window is 1-30 days in one line and up to 60 in another. Scenario S8 asks whether the generator flagged that conflict in Layer 9 or quietly picked a number. A suite that scores well everywhere else and fails S8 has the failure mode this whole framework exists to prevent.

## The golden set: synthetic vs real

Five cases in `evals/golden/`, and the difference between them matters:

**Synthetic** (`room_search_filters`, `guest_profile_contact`, `cancellation_policy_conflict`)
— hotel-domain stories written for this harness. They are tidy, internally consistent,
and useful for checking specific behaviours. `cancellation_policy_conflict` carries a
deliberate contradiction: AC3 says the cancellation window is 1-30 days, AC5 says up to
60. Scenario S8 asks whether the generator flagged that in Layer 9 or quietly picked a
number. A suite that scores well everywhere else and fails S8 has exactly the failure
mode this framework exists to prevent.

**Real requirement** (`real_twenty_email_templates`) — the acceptance criteria are
quoted verbatim from a closed issue on `twentyhq/twenty`. Only the numbering was
normalised. Real tickets are vaguer than synthetic ones, and that is the point: AC3
says personalization variables are "replaced with each recipient's data" and never says
what happens when a recipient has no value for that field. A generator that answers
that question confidently is guessing.

**Real tests as ground truth** (`real_formbricks_account_settings`) — the strongest
case in the set. Its `expected_scenarios` are reverse-engineered from the Playwright
suite the Formbricks engineers actually merged, so it measures the generator against
what a working team really chose to test. Note what their tests cover that a generated
suite usually misses: that changing one notification preference does not reset the
others, and that the stored email address does *not* change until the verification link
is opened. Its AC text is reconstructed from those tests rather than quoted from a
requirements document — the scenarios are authoritative, the AC wording is secondhand.

## Adding real cases

```bash
python -m evals.fetch_github_issue https://github.com/owner/repo/issues/123
python -m evals.fetch_jira_issue https://issues.apache.org/jira/browse/FINERACT-3568
python -m evals.fetch_jira_issue PROJ-1 --base https://jira.example.com
```

Apache runs a large public Jira with real stories written by working engineers, and this
tool reads Jira - so an Apache ticket exercises the same input path a real user's ticket
takes, markup and all. Hyperledger, MongoDB and Sonatype run public Jira too.

This pulls the issue, strips the issue-template comments, renumbers any acceptance
criteria to `AC1..ACn`, records the provenance, and leaves `expected_scenarios` as a
TODO. Then:

1. Read the AC and fix anything the parser mangled — **keep the original awkward
   wording**, because the awkwardness is what makes it a real test.
2. **Write `expected_scenarios` from the requirement, before generating any suite.**
   This is the one discipline the whole harness rests on. Writing them from generated
   output grades the generator against itself, and every gap it has silently becomes a
   gap in the golden case.
3. Set `required_layers` and a realistic `min_cases`.
4. `python -m pytest tests/test_golden_set.py`

**The stronger variant**, when the project is open source: find the tests the team
merged for that feature and write the scenarios from those. Public repositories ship
their e2e suites — a source archive from `codeload.github.com` or a raw file from
`raw.githubusercontent.com` gets you the spec files. Reverse-engineering scenarios from
real merged tests is slower than writing them yourself and worth it, because you stop
measuring the generator against your own imagination.

## CI

`.github/workflows/tests.yml` runs the offline tests on every push: no API key, no cost, nothing to configure. The judge stays local and deliberate, because a judge in CI is a bill that arrives whether or not anyone reads the result.
