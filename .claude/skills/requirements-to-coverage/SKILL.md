---
name: requirements-to-coverage
description: "Run the full requirements-to-tested-feature chain with this repo's MCP tools: meeting transcript or Jira ticket in, structured story out, 9-layer test cases generated against AC and mockups, styled Excel exported and attached back to the ticket. Use this whenever someone wants test cases from a Jira ticket, a transcript or raw acceptance criteria; whenever they mention generating coverage, writing test cases for a story, or turning a refinement call into a ticket; and whenever they name a ticket key and ask what to test."
---

# Requirements to coverage

This repo exposes eight MCP tools. Chained correctly they take a refinement call to an attached test suite in about three minutes. Chained carelessly they produce a confident Excel file full of tests for a ticket nobody read.

## The two entry points

**From a transcript** (the refinement call happened, no ticket exists yet):
`extract_ac_from_transcript` → review → `refine_extracted_ac` if needed → `create_jira_ticket_from_extraction` → continue below.

**From a ticket** (the story already exists):
`fetch_jira_ticket_with_images` → continue below.

**Then, both paths:**
`generate_qa_test_cases` → review → `export_test_cases` → `attach_to_jira`.

## Where the quality actually comes from

The generation call is the easy part. The quality of the output is decided before and after it.

### Before: number the AC lines

The AC text you pass to `generate_qa_test_cases` should have numbered lines — `AC1:`, `AC2:`. This is not cosmetic. It is what makes traceability machine-checkable: the generator cites the number in each case's `ac_ref`, and `evals/coverage.py` can then tell you which requirements have no test behind them. Unnumbered prose AC gives you a suite nobody can audit.

If the ticket's AC is a wall of prose, renumber it before generating and say that you did.

### Before: always fetch the mockups

Use `fetch_jira_ticket_with_images`, not `fetch_jira_ticket`, whenever the ticket has attachments. UI and Field layer cases generated without mockups are guesses about a screen the generator never saw — plausible, generic, and wrong in the specifics that matter. With mockups, those layers ground in real labels, real defaults, real states.

Images are capped at five per call to bound token cost. With more than five, say in the report which states were not shown.

### After: read Layer 9 before anything else

The Ambiguity layer is where the generator reports what it could not resolve. These are the findings worth a human's attention — they are questions for the BA, and they are the thing that would otherwise surface in production. Read them first and surface them in your summary. Everything else in the suite is a test case; Layer 9 is a decision someone needs to make.

### After: check coverage before you attach

Do not attach a suite you have not measured. At minimum, confirm every AC line has a case tracing to it. If the suite is for one of the golden cases, run the harness:

```bash
python -m evals.run_evals --no-judge --cases <golden_case_id>
```

For a real ticket, check the `ac_ref` fields against the numbered AC lines directly. An uncovered AC line is worth mentioning in your summary even if you attach anyway — the team can decide, but only if they know.

For a suite going to a client or a team, run the `test-suite-council` skill before attaching. Five specialist reviewers reading in parallel catch what one pass does not.

## Reporting back

After attaching, tell the person what happened in a form they can act on:

```
<TICKET-KEY>: <N> test cases attached as <filename>

Layers:     UI 12 | Field 15 | Conditional 8 | ... 
AC coverage: <X>% — AC4 and AC7 have no test case
Mockups:    3 of 3 used

Questions for the BA (Layer 9):
1. ...
2. ...
```

The layer counts show the framework was applied rather than summarized. The coverage line is the number a QA lead will ask for. The questions are the part that saves the team a sprint.

## Things that go wrong

- **The generator returns markdown-fenced JSON.** The parser strips fences already. If parsing still fails, the raw output is in the error — read it rather than retrying blindly.
- **`attach_to_jira` succeeds but the file looks empty.** Check `export_test_cases` returned a path and that the path still exists; the export and the attach are separate steps.
- **A huge ticket produces a thin suite.** Usually the AC was passed without the mockups, or the description came through as flattened ADF that lost its structure. Check what `fetch_jira_ticket_with_images` actually returned before blaming the prompt.
- **This is a personal project using personal credentials and synthetic data.** It is not enterprise-cleared. Do not point it at a client's live Jira without their security review and approval.
