# Agentic QA — Demo & Setup Guide

Automated QA test-case generation, driven from plain English inside Claude.

You point Claude at a Jira ticket (or a meeting transcript), and it reads the
requirements — including any UI mockups attached to the ticket — and produces
50–80 structured test cases across a 9-layer coverage framework, delivered as a
styled Excel file attached back to the ticket. A task that normally takes ~6 hours
of manual test design runs in ~3 minutes of agent time + a short human review.

---

## What you need before the demo

| Requirement | How to get it |
|---|---|
| **Python 3.13** | <https://www.python.org/downloads/> (tick "Add to PATH" on install) |
| **Claude Code** | The CLI / VS Code extension you sign into with a Claude account |
| **Anthropic API key** | <https://console.anthropic.com> → API Keys (`sk-ant-...`) |
| **Jira Cloud account** | Any Atlassian Cloud site (e.g. `yourcompany.atlassian.net`) |
| **Atlassian API token** | <https://id.atlassian.com/manage-profile/security/api-tokens> |

> Cost is about **$0.05–0.10 per ticket**. Nothing is published or sent anywhere
> except the Excel file attached back to the Jira ticket you point it at.

---

## Setup (one time, ~5 minutes)

### 1. Get the code

```bash
git clone https://github.com/GoroJR/agentic-qa-mcp.git
cd agentic-qa-mcp
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Create a `.env` file in the project root

```
ANTHROPIC_API_KEY=sk-ant-...
ATLASSIAN_EMAIL=you@company.com
ATLASSIAN_API_TOKEN=ATATT...
ATLASSIAN_SITE=yourcompany.atlassian.net
CLAUDE_MODEL=claude-sonnet-5-6
DEFAULT_EXPORT_DIR=./output
```

### 4. Register the server with Claude Code

Run this **from inside the project folder**:

```bash
claude mcp add agentic-qa --scope project -- python -m src.server
```

> On Windows, if `python` isn't found, use the full path, e.g.
> `claude mcp add agentic-qa --scope project -- C:\Python313\python.exe -m src.server`

### 5. Verify it connected

```bash
claude mcp list
```

You should see: `agentic-qa  ✓ Connected`

That's it. Open Claude Code in the project folder and type one of the demo
prompts below.

---

## The 9-layer coverage framework (what makes the output good)

Instead of summarizing requirements, the agent converts each one into executable
test cases across nine angles. Every row in the Excel is tagged with its layer and
the requirement line it traces back to.

1. **UI** — screen loads, layout matches the mock, labels/buttons/fields present
2. **Field** — per-field validation: required/optional, format, limits, defaults
3. **Conditional Logic** — if X is selected, what becomes enabled/required/hidden
4. **Combination** — single / multiple / all / removed / switched selections
5. **Action** — Save, Next, Apply, Cancel, Close, navigation
6. **Persistence** — values retained on navigate-away, refresh, save/reopen
7. **Integration** — payloads, API responses, reload, stale-data prevention
8. **Accessibility / Automation** — stable selectors, keyboard nav, focus order
9. **Ambiguity** — unclear/conflicting requirements are flagged, **not guessed**

---

## Three demo scenarios

Run them in this order — each one adds a capability on top of the last.

### Scenario 1 — Existing ticket → 9-layer tests → Excel (the baseline)

**Use for:** showing the core value fast and reliably. Pick any Jira ticket that
has written acceptance criteria (text only, no image needed).

**Type into Claude Code:**

> *Read Jira ticket KAN-7 using the agentic-qa tools, generate the 9-layer test
> cases, export to Excel, and attach the file back to the ticket.*

**What it demonstrates:** the agent reads a real ticket, produces a styled Excel
of 50–80 test cases organized by the 9 layers, and uploads it back. The boss sees
a finished deliverable land on the ticket.

---

### Scenario 2 — Meeting transcript → new ticket → tests (the "from a call" win)

**Use for:** the headline moment — going from a raw refinement-call transcript to a
created ticket *and* delivered test cases, with no manual writing in between.

A ready-made sample is included: **`sample_transcript.txt`** (a hotel "saved
searches" feature discussed in a standup).

**Type into Claude Code:**

> *Here's the refinement call transcript in sample_transcript.txt. Extract the
> requirements, create a Jira ticket from them, then generate the 9-layer test
> cases and attach them to the new ticket.*

**What it demonstrates:** the agent pulls structured acceptance criteria out of
messy conversation (including open questions and assumptions it flags rather than
inventing), files a properly labelled Jira ticket, then runs the full test
pipeline on it. This is the "refinement call to tested feature in minutes" story.

---

### Scenario 3 — Ticket with a UI mockup → vision-grounded tests (the differentiator)

**Use for:** showing that the agent doesn't just read text — it *looks at the
screen*. Pick (or create) a Jira ticket that has a UI mockup/screenshot attached.

**Type into Claude Code:**

> *Read Jira ticket KAN-12 with images using the agentic-qa tools, generate the
> 9-layer test cases grounded in the attached mockup, export to Excel, and attach
> back to the ticket.*

**What it demonstrates:** the agent downloads the mockup, analyzes it with vision,
and writes UI/Field test cases tied to elements that are actually on the screen —
even buttons or fields the written requirements never mentioned. Those rows are
marked `Mockup-derived` so reviewers can see where they came from.

---

## The main win

The mechanical 95% of test-case design is now automated. A flow that was a
refinement call + ~4 hours of test writing + review + manual upload becomes a
refinement call + ~3 minutes of agent runtime + ~45 minutes of human review.

The agent doesn't replace the tester — it removes the repetitive design and
formatting work and leaves the judgment calls to a person. Output is consistent in
structure (always the 9 layers, always traceable to a requirement line) and lands
in the team's existing tools (Jira + Excel), not a separate app.

---

## What's next (roadmap)

Shipped today: read tickets, create tickets from transcripts, vision-grounded test
generation, styled Excel delivery, attach-back to Jira.

Planned improvements:

- **Eval harness** — a golden set of validated tickets run regularly to measure
  coverage and catch quality drift automatically.
- **LLM-as-judge scoring** — a second pass that grades each generated test case
  and surfaces weak ones for review before export.
- **Jira webhook trigger** — the pipeline runs automatically when a ticket is
  created, with a notification on completion (no manual prompt).
- **Direct qTest / TestRail upload** — write test cases straight into the test
  management tool via its API instead of (or in addition to) the Excel file.
- **Multi-user, audit-logged version** — per-user credentials and a full audit
  trail of every run, for an internal pilot.

---

## Notes for the demo

- All tickets currently assume the **`KAN`** Jira project — point the prompts at
  ticket keys that exist in your site.
- Output files are written to the `output/` folder as well as attached to Jira.
- If the tools don't appear in a Claude Code session, restart Claude Code from
  inside the project folder so it re-reads the MCP registration.
