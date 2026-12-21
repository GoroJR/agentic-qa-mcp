---
name: test-suite-council
description: "Review a generated test suite with a council of five specialist QA reviewers (coverage gaps, automation readiness, accessibility, security, ambiguity) running in parallel, then synthesize their findings into one prioritized report. Use this whenever someone asks for a test suite to be reviewed, critiqued, audited or sanity-checked; whenever a suite has just been generated and is about to be sent to a team or attached to a ticket; and whenever someone asks 'is this coverage good enough' or 'what did we miss'. Also use it for a suite written by a human, not just a generated one."
---

# Test suite council

One reviewer reading a 60-case test suite finds what one reviewer looks for. Five specialists reading it in parallel find five different classes of problem, and the overlap between them is where the real issues are. This skill convenes that panel and chairs it.

## Why a council rather than one careful pass

A single review pass on a large suite drifts. It reads the first ten cases closely, notices a pattern, and spends the rest of its attention confirming that pattern — so whatever the first ten cases did not contain goes unfound. Splitting the work by *lens* rather than by *section* avoids this: each reviewer reads the whole suite, but only for one thing. The accessibility reviewer reads all 60 cases asking only about accessibility, and finds the gap in case 54 that a sequential reader would have skimmed.

The synthesis step matters as much as the panel. Five reports handed to a QA lead is worse than one, because nobody reads five. Your job as chair is to produce the single report.

## The panel

Five subagents in `.claude/agents/`:

| Agent | Lens |
| --- | --- |
| `coverage-gap-reviewer` | Would a product owner sign off? Which AC lines have no real test? |
| `automation-readiness-reviewer` | Could this be turned into Playwright specs without asking questions? |
| `accessibility-coverage-reviewer` | Is Layer 8 real coverage or a tick-box? WCAG 2.2 AA. |
| `security-coverage-reviewer` | Does the suite consider users who do not behave? |
| `ambiguity-reviewer` | Did it flag unclear requirements, or quietly guess? |

## Running the council

**Gather the inputs first.** Every reviewer needs the same three things, so collect them once:

1. The generated suite — a JSON file from `output/`, an exported `.xlsx`, or the raw result of `generate_qa_test_cases`.
2. The acceptance criteria the suite was generated from, with its `AC1`/`AC2` numbering intact. Without this the coverage and ambiguity reviewers have nothing to review against.
3. Any mockups, if the suite was generated with vision.

If the suite came from a Jira ticket, `fetch_jira_ticket_with_images` gets you all three in one call.

**Dispatch all five in a single turn** so they run concurrently rather than one after another. Give each one the file paths, not the file contents — they have `Read` and a 60-case suite pasted five times is wasteful.

**Then synthesize.** This is the part that takes judgement:

- **Find the overlaps.** When two reviewers independently flag the same case, that is your highest-confidence finding, and it leads the report. The automation reviewer calling TC23 vague and the ambiguity reviewer calling TC23's expectation invented are the same underlying defect seen from two sides.
- **Resolve the conflicts.** Reviewers will sometimes disagree — one calls a case thorough, another calls it padding. Do not average them. Read the case yourself and say which is right, and why.
- **Cut the noise.** Five reviewers produce findings that are individually true and collectively unreadable. A finding that affects 40 cases is one finding with a pattern, not 40 line items.
- **Rank by what it costs to leave in.** A missing authorization test outranks a vague step, which outranks a mislabelled layer.

## Report structure

Use this shape. A QA lead should be able to read the first section and stop.

```markdown
# Test suite review: <ticket key or AC title>

**Verdict:** <Ship / Ship with fixes / Not ready> — <one sentence of reasoning>
**Suite:** <N> cases across <M> layers | AC coverage <X>% (<covered>/<total>)

## Must fix before this goes to the team
<The findings that would cause real damage. Usually 1-5. Each with tc_id/AC refs
and what specifically to change.>

## Worth fixing
<Real but not blocking.>

## Questions for the BA
<From the ambiguity reviewer, numbered, ready to take to refinement.>

## What this suite does well
<Genuinely. A review that only lists problems gets discounted as noise, and the
things the generator got right are the things you do not want changed next time.>

## Panel notes
<One line per reviewer on what they found, so someone can go deeper if they want.>
```

## Anchor the review in numbers first

Before dispatching, run the deterministic checks — they are free, take seconds, and stop the panel from arguing about facts:

```bash
python -m evals.run_evals --no-judge --cases <golden_case_id>
```

For a suite that is not part of the golden set, the structural checks and AC coverage can still be run directly on the JSON. Put the resulting AC coverage percentage in the report header. "AC coverage 71%, four lines untested" is a fact; "coverage feels thin" is an opinion, and only one of them survives contact with a sprint planning meeting.

## When a smaller panel is right

Convening five reviewers on an eight-case suite wastes everyone's time. Use judgement:

- **Small suite, one obvious concern** — invoke the single relevant reviewer directly.
- **An API-only ticket** — skip the accessibility reviewer and say in the report that you did.
- **A suite already reviewed, now re-reviewed after fixes** — run only the reviewers who raised findings last time.

Always say in the report which reviewers ran. A reader who assumes accessibility was covered when it was skipped is worse off than one who knows it was not.
