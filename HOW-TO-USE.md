# Agentic QA — what each tool does and how to use it

This document explains the capabilities the agent exposes, how to trigger each one
from Claude, and what you get back. Share it with the team as the reference for
what the tool can do.

## How you actually use it

You don't memorize commands. You talk to Claude in plain English and it picks the
right tool(s) for the job. There are two ways to work:

- **Describe the goal** and let Claude chain the steps:
  *"Read ticket KAN-7, generate test cases, export to Excel, and attach them back."*
  Claude will call four tools in order on its own.
- **Ask for one step** when you want control:
  *"Just fetch ticket KAN-7 and show me the description."*

Under the hood there are **8 tools** in three groups: reading from Jira, generating
and delivering tests, and turning a meeting transcript into a ticket. Each one below
shows: what it does, what to say to Claude, and what you get.

---

## Group 1 — Reading from Jira

### 1. `fetch_jira_ticket`
- **What it does:** Reads a ticket and returns its summary, description (converted
  from Jira's rich format to clean plain text), status, and browse URL. Text only —
  no attachments.
- **Say to Claude:** *"Fetch Jira ticket KAN-7 and show me the description."*
- **You get back:** The ticket's summary, plain-text acceptance criteria, status,
  and a link. Use this to confirm you're working the right ticket before generating.

### 2. `fetch_jira_ticket_with_images`
- **What it does:** Same as above, **plus** it downloads any image attachments
  (PNG, JPG, GIF, WEBP) — UI mockups, screenshots — to a local folder so they can
  feed the vision step. Large images are auto-resized to keep cost predictable.
- **Say to Claude:** *"Fetch ticket KAN-12 with images."*
- **You get back:** Everything from tool 1, plus a list of downloaded images (with
  local paths) and a note of any non-image files it skipped.

---

## Group 2 — Generating and delivering test cases

### 3. `generate_qa_test_cases`
- **What it does:** Produces 50–80 executable test cases across the 9-layer
  framework (UI, Field, Conditional Logic, Combination, Action, Persistence,
  Integration, Accessibility/Automation, Ambiguity). If you give it the mockup
  images from tool 2, it grounds the UI/Field cases in what's actually on screen.
- **Say to Claude:** *"Generate the 9-layer test cases for this ticket"* — or, with
  visuals: *"...grounded in the attached mockup."*
- **You get back:** A count of how many test cases were generated, a breakdown by
  layer, how many images were used, and a cached result the next tools reuse (so it
  doesn't re-run the expensive step).

### 4. `export_test_cases`
- **What it does:** Writes the generated test cases to a styled Excel file (and/or
  CSV) matching the standard QA delivery template — 9 columns including a
  color-coded **Layer** column and an **AC Ref** column linking each test back to
  the requirement line it came from.
- **Say to Claude:** *"Export those test cases to Excel."* (or *"to CSV"* / *"both"*)
- **You get back:** The path to the generated `.xlsx` (and/or `.csv`) file in the
  `output/` folder.

### 5. `attach_to_jira`
- **What it does:** Uploads a file (the Excel you just generated) as an attachment
  on a Jira ticket.
- **Say to Claude:** *"Attach that Excel file back to ticket KAN-7."*
- **You get back:** Confirmation of the upload, so the deliverable lives on the
  ticket for the whole team.

---

## Group 3 — Turning a meeting transcript into a ticket

### 6. `extract_ac_from_transcript`
- **What it does:** Reads a raw refinement / grooming call transcript (Zoom, Meet,
  Teams, or pasted notes) and pulls out a structured story: title, user story, every
  acceptance criterion with a confidence level, open questions, implicit assumptions,
  unresolved conflicts, and an effort estimate. **It never invents requirements** —
  implied items are marked low-confidence, disagreements are flagged, not guessed.
- **Say to Claude:** *"Extract the requirements from this transcript"* (and paste it,
  or point at a file like `sample_transcript.txt`).
- **You get back:** The detected type (Story/Bug/Task), the title, counts of ACs /
  open questions / assumptions / ambiguities, the complexity estimate, and the full
  structured extraction for review.

### 7. `refine_extracted_ac`
- **What it does:** After you answer the open questions, it folds your answers in —
  promoting unsure ACs to confirmed, resolving conflicts, and clearing the questions.
- **Say to Claude:** *"Answers: [your answers in plain English]. Refine the extraction."*
- **You get back:** An updated, tighter extraction with fewer open questions —
  ready to become a ticket a developer can actually pick up.

### 8. `create_jira_ticket_from_extraction`
- **What it does:** Creates a real Jira ticket from the (refined) extraction, with a
  clean human-readable description (user story + ACs + open questions + assumptions)
  and provenance labels: `type:story`, `source:transcript`, `generated:agentic-qa`.
- **Say to Claude:** *"Create the Jira ticket from that."*
- **You get back:** The new ticket key and link, plus the labels applied. By default
  it's created in the **KAN** project — name a different project key if needed.

---

## Putting it together — common end-to-end requests

**A) Existing ticket → delivered tests (most common):**
> *"Read ticket KAN-7, generate the 9-layer test cases, export to Excel, and attach
> the file back to the ticket."*
> → Claude runs tools 1 → 3 → 4 → 5.

**B) Ticket with a mockup → vision-grounded tests:**
> *"Read ticket KAN-12 with images, generate test cases grounded in the mockup,
> export to Excel, and attach back."*
> → Claude runs tools 2 → 3 (with images) → 4 → 5.

**C) Meeting transcript → new ticket → tests:**
> *"Extract the requirements from `sample_transcript.txt`, create a Jira ticket,
> then generate the 9-layer test cases and attach them to the new ticket."*
> → Claude runs tools 6 → 8 → 3 → 4 → 5. (Add tool 7 in between if you want to
> answer the open questions first.)

---

## Good to know

- **You don't pass file paths or IDs by hand.** Claude carries the output of one
  step into the next automatically — you just describe the goal.
- **New tickets default to the `KAN` project** and your Jira's default issue type.
  Change the project in your prompt if yours is different.
- **Cost** is about $0.05–0.10 per ticket. Nothing is sent anywhere except the file
  attached back to the Jira ticket you point it at.
- **Human review stays in the loop.** The agent does the mechanical 95% (drafting
  and formatting); a tester reviews before anything is final.
