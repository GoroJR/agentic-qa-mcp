---
name: generator-evals
description: "Run and interpret the eval harness that scores this repo's 9-layer test generator: deterministic structural checks, AC traceability coverage, and an optional LLM judge over a golden set. Use this whenever someone changes the generation prompt, swaps the model, or asks whether the generator got better or worse; whenever they ask how good the output is, how to measure it, or what the coverage number is; and before claiming any improvement to the generator."
---

# Generator evals

The 9-layer generator makes a claim: 40-90 test cases, every AC line covered, ambiguity flagged rather than guessed. This harness is what turns that from a sentence in a README into a number you can defend in an interview or a client meeting.

## The rule this exists to enforce

**Never claim the generator improved without a before and after.** Prompt changes are seductive: a new instruction reads better, the one output you eyeball looks better, and the change ships. Then AC coverage quietly drops four points because the model spent its attention elsewhere. Run the harness before the change, run it after, compare. If you did not measure it, say "I changed the prompt" rather than "I improved the prompt".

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

## Adding golden cases

The current three are synthetic hotel-domain stories. Synthetic cases flatter the generator: they are cleanly written, internally consistent except where the conflict is deliberate, and nothing like a real ticket. **Real public Jira tickets are the upgrade that matters most** — Apache, MongoDB and Hyperledger all run public Jira with real stories, real attachments and real messiness.

To add one:

1. Copy a real ticket's description into `acceptance_criteria`, renumbering the AC lines as `AC1:`, `AC2:`. Keep the awkward phrasing — that is the point.
2. Write `expected_scenarios` as `S1`, `S2`, ... describing behaviours a good suite must test. Write them from the requirement, before looking at any generated output, or you will be grading the generator against itself.
3. Set `required_layers` and a realistic `min_cases`.
4. Record where it came from in `source`.
5. Run `python -m pytest tests/test_golden_set.py` — it checks the numbering and structure before you waste a generation run on a malformed file.

## CI

`.github/workflows/tests.yml` runs the offline tests on every push: no API key, no cost, nothing to configure. The judge stays local and deliberate, because a judge in CI is a bill that arrives whether or not anyone reads the result.
