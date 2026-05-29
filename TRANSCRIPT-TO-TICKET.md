# From a Zoom call to a Jira ticket — worked examples + quick guide

This is the part people don't believe until they see it: you paste a messy
refinement-call transcript, and the agent files a clean, properly structured Jira
ticket — extracting the user story, every acceptance criterion, the things the team
*didn't* resolve, and the things they silently assumed.

It does this with three tools that chain together:

| Tool | What it does |
|---|---|
| `extract_ac_from_transcript` | Transcript → structured story (title, user story, ACs with confidence, open questions, implicit assumptions, ambiguity flags, complexity). Saves the result to a cache file. |
| `refine_extracted_ac` *(optional)* | You answer the open questions; it folds the answers in, promotes low-confidence ACs, and resolves conflicts. |
| `create_jira_ticket_from_extraction` | Turns the (refined) extraction into a real Jira ticket with a human-readable body and provenance labels. |

The key design choice: **it never invents requirements.** If the team only *implied*
something, it's marked low-confidence. If two people disagreed and didn't resolve it,
it goes in "ambiguity flags," not the AC list. If something was raised but not agreed,
it becomes an open question. That's what makes the output trustworthy.

---

## Example A — one prompt, end to end

Use the included sample (`sample_transcript.txt` — a standup where the team discusses
a "saved searches" feature for hotel search).

**You type in Claude Code:**

> *Read the transcript in `sample_transcript.txt`, extract the requirements, and
> create a Jira ticket from them.*

**What the agent does (and tells you):**

1. Calls `extract_ac_from_transcript`. This is the real result from `extraction.log`:

   ```
   Extracted as: Story  ("Enable users to save and manage hotel search criteria")
     Acceptance criteria:  10
     Open questions:        3
     Implicit assumptions:  4
     Ambiguity flags:       0
     Estimated complexity:  M
   ```

2. Calls `create_jira_ticket_from_extraction`, which files a ticket like this:

   ```
   Summary:  Enable users to save and manage hotel search criteria
   Type:     Tarea           (your Jira's default issue type)
   Labels:   type:story, source:transcript, generated:agentic-qa

   Description:
   ──────────────────────────────────────────────────────────
   User Story:
   As a logged-in user, I want to save my hotel search criteria so that I can
   re-run a search later without re-entering everything.

   Acceptance Criteria:
   - The full search criteria (destination, dates, price range, amenities) can be
     saved to the user's account
   - A user can save up to 10 searches per account
   - Saved searches persist and are tied to the account (sync across devices)
   - Saved searches appear in a separate "My Saved Searches" section under the user menu
   - Each saved item shows a query summary (e.g. "Madrid, Aug 1-5, 2 adults, $100-200")
   - Saving requires at least a destination; empty searches cannot be saved
   - Only logged-in users can save; anonymous users cannot
   - Attempting to save an 11th search prompts the user to delete one first
   - Saved searches do not expire
   - A saved search whose check-in date is in the past is marked as "stale"

   Open Questions:
   - Should the 10-search limit be configurable / revisited later?
   - Can a stale saved search still be re-run, or is it read-only?
   - What is the exact wording of the "delete one first" message?

   Implicit Assumptions:
   - An account / login system already exists
   - There is an existing hotel search with filters to save
   - Re-running a saved search uses live availability and pricing, not a snapshot
   - The user menu already exists to host the "My Saved Searches" section

   Estimated Complexity: M

   ---
   Generated from meeting transcript via agentic-qa-mcp.
   ──────────────────────────────────────────────────────────
   ```

   > AC wording and counts will vary slightly run to run (it's an LLM) — the counts
   > above are from the real logged run. The structure is always the same.

That's the whole story → ticket flow in one prompt. From here you can keep going
("...now generate the 9-layer test cases and attach them to the ticket you just
created") to land tests on the brand-new ticket.

---

## Example B — with a refinement pass (higher quality)

The agent flags 3 open questions. Instead of shipping the ticket with gaps, answer
them first so the ACs come out sharper.

**Step 1 — extract only:**

> *Extract the requirements from `sample_transcript.txt` but don't create the ticket
> yet — show me the open questions and ambiguities first.*

The agent runs `extract_ac_from_transcript` and shows you the open questions:

```
1. Should the 10-search limit be configurable / revisited later?
2. Can a stale saved search still be re-run, or is it read-only?
3. What is the exact wording of the "delete one first" message?
```

**Step 2 — answer them in plain English:**

> *Answers: (1) Keep 10 fixed for v1, no admin setting. (2) Stale searches can still
> be re-run, we just show a "dates passed" badge. (3) Message: "You've reached your
> 10 saved searches. Delete one to save a new search." Now refine the extraction.*

The agent runs `refine_extracted_ac`. It promotes those items into firm acceptance
criteria and clears the resolved questions.

**Step 3 — create the ticket:**

> *Looks good — create the Jira ticket now.*

`create_jira_ticket_from_extraction` files the ticket with the tightened ACs and
zero open questions. This is the recommended path for anything real — it's the
difference between "a ticket" and "a ticket a developer can actually pick up."

---

## What you end up with

A real Jira ticket that:
- has a clean **user story** in standard form,
- lists **every acceptance criterion** the team agreed on, each traceable to what was said,
- separates **open questions / assumptions / conflicts** so nothing gets silently invented,
- is **labelled** so anyone can see it came from a transcript (`source:transcript`),
- and is ready to feed straight into test-case generation.

---

## Quick guide (copy-paste cheat sheet)

**Fastest (one shot):**
> Read the transcript in `<file>.txt`, extract the requirements, and create a Jira
> ticket from them. Then generate the 9-layer test cases and attach them to the new ticket.

**Recommended (review before filing):**
> 1. Extract the requirements from `<file>.txt` — show me the open questions first, don't create the ticket yet.
> 2. Answers: <your answers in plain English>. Refine the extraction.
> 3. Create the Jira ticket, then generate the 9-layer test cases and attach them.

**Tips**
- Any transcript format works — Zoom AI Companion, Google Meet, Teams, or pasted
  notes. Speaker labels and timestamps are optional but help attribution.
- New tickets are created in the `KAN` project by default — change the project key
  in the prompt if yours is different.
- If the transcript is too short or off-topic, the agent returns "Unable to
  extract" rather than guessing — that's intentional.
- Tickets are created with your Jira's default issue type ("Tarea") and tagged
  `generated:agentic-qa` so they're easy to find and audit later.
