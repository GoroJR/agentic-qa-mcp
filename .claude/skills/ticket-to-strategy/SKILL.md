---
name: ticket-to-strategy
description: Produce a test strategy for a ticket - risk-ranked criteria, the level each test belongs at, blast-radius questions, what not to test, and exit criteria. Use when asked for a test plan, test strategy, risk assessment, or what to automate, rather than for a list of test cases.
---

# Ticket to test strategy

A test case list answers "what could I test?" A strategy answers the four
questions a list cannot:

- **What matters most here, and why?**
- **Where does each check belong?** (the cheapest level that detects the failure)
- **What else does this change touch?**
- **What should we deliberately not test, and when are we done?**

Use `generate_qa_test_cases` when someone needs cases to execute. Use this when
someone needs to decide where to spend effort.

## The chain

1. `fetch_jira_ticket` - get the ticket. Number the AC lines if they are not
   already numbered; every check downstream depends on stable AC ids.
2. `generate_qa_test_cases` - optional, but when a suite exists the strategy
   places each case at a level and marks some do-not-write.
3. `generate_test_strategy` - pass `ac_text`, and `cache_path` if you have a suite.
4. Read `clean` in the result **before** reading anything else.

## Reading the result

`ranked_risks` is sorted by a score computed in code from three judgements the
model supplied: impact, likelihood, and whether a failure is silent or loud.
The model never produces the number. If you disagree with a ranking, argue with
the judgement, not the arithmetic - and if the weights themselves are wrong,
they are constants at the top of `src/strategy.py`, meant to be tuned.

`failure_mode: silent` carries a 1.5x multiplier. A 500 gets noticed in minutes;
silently returning the wrong rows reaches a report or another team's database
first. This is usually why the top-ranked criterion is not the one anybody
expected.

## When `clean` is false

`problems` lists what failed. These are the ones that matter:

| Problem | What it means |
|---|---|
| `invented AC: AC8 does not exist` | The model made up a requirement and a number for it. Discard that entry. |
| `misquoted: AC1 matches only 10%` | A real AC number with a fabricated quote under it. This is the subtle one - the number checks out, the content does not. |
| `never judged: AC3` | A criterion was silently skipped. The quiet failure. |
| `100% of placements are e2e` | The strategy did not choose a level, it defaulted to the most expensive one. |
| `impact_rationale is too short` | A label where a reason should be. |

Run the same checks yourself on any strategy JSON, free and offline:

```bash
python -m evals.validate_strategy strategy.json --ac ticket.txt --suite suite.json
```

## What not to do with it

Do not present a strategy that failed its checks as though it passed. Do not
answer the blast-radius questions yourself - they exist precisely because
neither you nor the model can read the other teams' code, the release plan or
the list of existing consumers. Carrying an unanswered question to a human is
the correct outcome.

Do not let the strategy silently replace the test cases. They are different
artifacts for different readers: the suite is for whoever executes, the
strategy is for whoever decides.
