# Agentic QA MCP Server

An MCP (Model Context Protocol) server that compresses the requirements-to-tested-feature workflow from ~6 hours to ~50 minutes. It reads Jira tickets (including attached UI mockups), creates new tickets from meeting transcripts, generates production-grade test coverage across a 9-layer framework, and ships the result back to Jira as a styled Excel attachment — autonomously, from a single natural-language prompt in Claude Code or Claude Desktop.

Part of my **Agentic QA Engineer** journey at [github.com/GoroJR/agentic-qa-journey](https://github.com/GoroJR/agentic-qa-journey).

> ⚠️ Built on personal time, with personal accounts, and with synthetic hotel-domain acceptance criteria. Any enterprise use should go through proper security review and client approval.

---

## What it does

A QA engineer types this into Claude Code:

> *"Here's the transcript from the refinement call. Extract the requirements, create the Jira ticket, read any attached mockups, generate test cases, and attach them back."*

Claude autonomously chains 8 tools:

1. `extract_ac_from_transcript` — parses the meeting transcript into a structured story (title, user story, ACs with confidence flags, open questions, implicit assumptions, ambiguity flags)
2. `create_jira_ticket_from_extraction` — creates the live Jira ticket with full description + provenance labels (`type:story`, `source:transcript`, `generated:agentic-qa`)
3. `fetch_jira_ticket_with_images` — pulls the new ticket and downloads any attached mockup images locally (PNG/JPG/GIF/WEBP), auto-resizing large ones to keep vision tokens bounded
4. `generate_qa_test_cases` — calls Claude Sonnet 5.6 with the AC text **and the mockup images**, producing ~50–80 test cases across the 9-layer framework, with UI/Field tests grounded in what the screens actually show
5. `export_test_cases` — writes a styled `.xlsx` (and optionally `.csv`) matching the standard QA delivery template
6. `attach_to_jira` — uploads the Excel back to the ticket via the attachments API

Total runtime: ~3 minutes. Cost: ~$0.05–0.10 per ticket with Sonnet 5.6 + vision.

---

## The 9-Layer Test Design Framework

The core IP of this project. The prompt instructs Claude not to summarize AC, but to convert every requirement into executable coverage across:

| Layer | Validates |
| --- | --- |
| **1. UI** | Screen loads, layout matches mock, labels/buttons/fields visible, default states correct |
| **2. Field** | Per-field validation: required/optional, format, character limit, placeholder, default |
| **3. Conditional Logic** | Dependencies: if X is selected, what becomes enabled / required / hidden / reset |
| **4. Combination** | Single / multiple / all / removed / switched selections, edge combinations |
| **5. Action** | Save, Next, Save and Close, Apply, Cancel, Close X, navigation buttons |
| **6. Persistence** | Values retained on navigate away/back, save/reopen, refresh, session continuity |
| **7. Integration** | Request payloads, API responses, saved data, reload, stale-data prevention, scoping |
| **8. Accessibility / Automation** | data-track-ids, stable selectors, keyboard nav, focus order, validation messages |
| **9. Ambiguity** | Unclear or conflicting AC: doesn't guess — flags the ambiguity for human review |

Output Excel includes a color-coded `Layer` column and an `AC Ref` column linking each test case back to the AC line (or `Mockup-derived` if grounded in a visible UI element not mentioned in the AC).

---

## Architecture

```
                  ┌─────────────────────────┐
                  │     Claude Code         │  ← natural-language prompt
                  │     (or Claude Desktop) │
                  └────────────┬────────────┘
                               │  MCP / JSON-RPC over STDIO
                               ▼
                  ┌──────────────────────────────────┐
                  │   agentic-qa MCP server          │
                  │      (this repo)                 │
                  │                                  │
                  │  8 tools exposed:                │
                  │  • fetch_jira_ticket             │
                  │  • fetch_jira_ticket_with_images │
                  │  • generate_qa_test_cases        │
                  │  • export_test_cases             │
                  │  • attach_to_jira                │
                  │  • extract_ac_from_transcript    │
                  │  • refine_extracted_ac           │
                  │  • create_jira_ticket_from_     │
                  │    extraction                    │
                  └────┬──────────┬──────────────────┘
                       │          │
                       ▼          ▼
                  ┌──────────┐   ┌────────────────────┐
                  │   Jira   │   │  Claude API        │
                  │   API    │   │  (Sonnet 5.6 +     │
                  │          │   │   vision)          │
                  └──────────┘   └────────────────────┘
```

---

## Tech stack

- **Python 3.13** + the official `mcp` SDK (FastMCP)
- **Claude Sonnet 5.6** for AC extraction, test generation, and vision (swappable via `.env`)
- **Atlassian Cloud REST API v3** with API-token Basic Auth
- `httpx` for HTTP, `openpyxl` for styled Excel output, `Pillow` for image resize, `python-dotenv` for secrets

---

## Test design frameworks (v1 and v2)

The framework - how many layers, and what each one forces you to ask - is now
selected per run. Adding a third is a data change in `src/frameworks.py`, not a
code change.

| | `v1` (default) | `v2` |
| --- | --- | --- |
| Layers | 9 | 12 |
| Backend coverage | one `Integration` layer | five layers |
| Tiers | implicit | explicit `Frontend` / `Backend` / `Cross` |

**`v1`** is the original 9-layer framework and is unchanged — a snapshot test asserts
its prompt byte-for-byte, so results generated before frameworks were pluggable stay
comparable.

**`v2`** splits what runs in the browser from what runs on the server, because they
fail independently. A test that fills a form and sees an error message proves the
browser refused the input; it proves nothing about the server. Disable the JavaScript,
replay the request, and the same product may accept it happily. Under v2 a rule
enforced in both places is two test cases:

- **Frontend** — Render, Input, Logic, Action, ClientState, Accessibility
- **Backend** — Contract, ServerValidation, Authorization, DataIntegrity, SideEffects
- **Cross** — Ambiguity

`Authorization`, `ServerValidation` and `DataIntegrity` exist because a single
`Integration` layer tends to swallow them. `DataIntegrity` in particular asks what an
update does *not* change — the bug where saving one setting silently resets the others.

```bash
python -m evals.run_evals --framework v2 --no-judge
python -m evals.run_evals --cases real_formbricks_account_settings --framework v1 --no-judge
python -m evals.run_evals --cases real_formbricks_account_settings --framework v2 --no-judge
```

Running one golden case under both is how you find out whether the split actually buys
coverage, rather than assuming it does.

## Every generation is priced first and checked after

Two hooks in `.claude/settings.json` make this automatic rather than something
you remember to do.

**Before** — `estimate-generation-cost.sh` prices the call from its actual
acceptance criteria and returns `permissionDecision: "ask"`, so the confirmation
prompt carries the number:

```
About to generate test cases (v2) on claude-sonnet-5-6.

  acceptance criteria   3 line(s), ~2,001 input tokens
  estimated cost        $0.049   (range $0.020 to $0.196)

Thinking cannot be disabled on this model and is billed as output, so
the range is wide and the JSON you get back is the minority of the bill.
```

**After** — `validate-generated-suite.sh` runs the structural and traceability
checks on what came back and hands the findings to Claude in the same turn:

```
AUTOMATIC CHECK (v1, offline, no cost): 3 case(s) generated.
  AC coverage: 50.0%
  INVENTED AC REFERENCES:
    - TC02 cites AC9
  Those AC numbers are not in the requirement. Discard those cases.
  No case cites: AC2
  Cites no AC at all: TC03
```

### The rule both hooks follow

**A hook must never cost you a generation.** A cost estimator that blocks work,
or a validator that rejects a good suite because it could not parse the response
shape, is worse than not having one. Every internal failure exits 0 and lets the
normal permission flow continue; the only thing a broken estimator costs you is
the estimate. Neither makes a network call, so neither adds latency or a failure
mode to a call you are paying for.

The validator does not block either. The tool has already run and the money is
already spent, so refusing the result afterwards destroys output without
recovering anything. It reports loudly and leaves the decision upstream.

But it is **never silent**. The hooks import pydantic through
`evals/schemas.py`, and a bare `python` on PATH is the system interpreter
without this project's dependencies — so the wrappers try
`.venv/Scripts/python.exe` and `.venv/bin/python` **before** PATH. When the
checks cannot load anyway, the validator says so:

```
AUTOMATIC CHECK DID NOT RUN - the suite is UNVERIFIED.
  ModuleNotFoundError: No module named 'pydantic'
  Do not read this absence of findings as a clean suite.
```

An empty result reads as "nothing wrong", which is the most misleading thing a
checker can report.

And it says so every time: **these checks cover structure, traceability and
coverage only.** A case that invents a requirement in fluent QA English with a
real AC number attached passes all of them.

---

## Knowing what a run costs before you pay for it

```bash
python -m evals.estimate_cost --case real_formbricks_survey_status_menu
python -m evals.estimate_cost --all --judge --strategy
```

With `ANTHROPIC_API_KEY` set it calls the **free** token-counting endpoint and
input is exact. Without one it falls back to a stated chars-per-token ratio and
labels every figure an estimate rather than pretending otherwise.

| Run | Expected | Worst case |
|---|---|---|
| One case, v1 + v2 | **$0.13** | $0.53 |
| One case + judge + strategy | $0.26 | $0.88 |
| Whole golden set, v1 + v2 | $1.32 | $5.41 |
| Whole set + judge + strategy | $2.24 | $7.83 |
| Whole set + judge, on Opus | **$3.45** | **$12.91** |

### Why the range is wide, and why that is the honest answer

On `claude-sonnet-5-6` and `claude-opus-5-6` **thinking cannot be turned off,
and thinking tokens are billed as output tokens.** The JSON suite you can read
is the minority of the bill. An estimate built by counting the JSON is wrong by
several times, so this tool models thinking explicitly at 0.8x to 4x the visible
output and prints that assumption instead of burying it.

Replace that band with a measurement after your first run —
`response.usage.output_tokens` is the real number, and it is specific to your
prompts and effort setting.

---

## Ground truth: grading against what a real team accepted

A golden case whose scenarios you wrote yourself is a closed loop — the examiner
also wrote the syllabus. `evals/mine_ground_truth.py` breaks it.

For a public project, the tests a team merged are the tests that team
**accepted**: reviewed, running in CI, written by people solving the problem
rather than demonstrating an AI. Apache commits carry the Jira key, so the
implementing commit is findable in a local clone — no API token, no rate limit.

```bash
python -m evals.mine_ground_truth FINERACT-3195 --repo /path/to/fineract
python -m evals.mine_ground_truth FINERACT-3195 --repo /path/to/fineract \
    --ac ticket_ac.txt --out evals/golden/real_fineract_3195.json
```

It reports the commits, the test files they touched, **where those tests live**,
and the test names themselves — which in Java are the richest intent statements
in any ecosystem (`reversedSavingsTransactionMirrorsTheEntriesStoredForIt`).

### What five real tickets showed

| Ticket | Placement | Named tests |
|---|---|---|
| FINERACT-2938 | unit 89% · behaviour 7% · integration 2% | 127 |
| FINERACT-2940 | unit 77% · integration 16% · behaviour 5% | 124 |
| FINERACT-3195 | unit 87% · integration 12% | 64 |
| FINERACT-2520 | unit 72% · behaviour 18% · integration 9% | 56 |
| FINERACT-3214 | integration 100% | 2 |

**72–89% unit, and no end-to-end tests at all.** That is not an opinion about
the test pyramid; it is what Apache reviewers merged. Any placement advice that
routes most work to e2e is contradicted by evidence rather than by preference.

### Frontend: a different chain, and a harder lesson

GitHub-native repos do not carry the ticket in the commit, so the chain runs
**PR → commit → tests** instead. `evals/mine_github_pr.py` walks it, and adds
the check that matters most: a PR's test plan names the files that were
supposed to be written, the boxes are usually ticked, and nobody re-reads it
after the merge.

```bash
python -m evals.mine_github_pr 8306 --repo formbricks/formbricks --clone /path/to/clone
```

On the first real run, against merged PR formbricks/formbricks#8306:

```
TEST PLAN vs WHAT LANDED
  MISSING [e2e]  apps/web/playwright/eng-969.spec.ts  <- claimed, never added
  OK      [unit] apps/web/modules/survey/list/lib/query.test.ts
  OK      [unit] apps/web/modules/survey/list/hooks/use-update-survey-status.test.ts
```

The PR ticked *"Auto-generated Playwright spec covers each AC"*. That file is
absent from the merge commit and from every commit on main. **Six of its nine
acceptance criteria have no automated test** — the status indicator, the menu
closing, both toasts, the read-only gate, the draft gate. The two tests that
landed cover React Query cache mechanics, which no criterion mentions.

It also records **provenance**. That PR says: *"Generated by /ship-ticket.
Curated by the pipeline. Author owns the final review and merge."* The tests are
AI-written and human-merged, which is real evidence about **what survives
review** — and not evidence about what an expert writes unaided. The Fineract
cases answer that second question; this one does not, and the case file says so.

### Comparing your suite against theirs

```bash
# The baseline alone - what the team covered. No API key, no generation.
python -m evals.compare_to_ground_truth --golden real_formbricks_survey_status_menu

# The three lists, straight from the report the evals just wrote.
python -m evals.run_evals --cases real_formbricks_survey_status_menu --framework v2 --no-judge
python -m evals.compare_to_ground_truth --golden real_formbricks_survey_status_menu \
    --report latest --framework v2
```

`--report latest` reads `evals/results/`, so there is no path to look up. It
refuses rather than guesses: a failed run, a case the report does not hold, or a
report written before suites were kept each get a message naming the problem,
instead of comparing against an empty suite and reporting that the generator
found nothing.

Three lists, and **the counts are not a score**:

- **TEAM ONLY** — the generator missed it. The most valuable list, because every
  entry came from someone who knew the system.
- **GENERATOR ONLY** — judge each one. *Not automatically padding:* on the
  Formbricks case six of nine criteria have no team test, so a case covering the
  read-only gate is filling a real gap, not inventing work.
- **BOTH** — the least interesting list and the one people quote.

Matching is deterministic: token overlap after camelCase splitting and stopword
removal, so `rejectsDifferentCurrency` can match a verbose prose case for free.
Scores land in three bands, and the middle one is **reported rather than
guessed** — in the demo run it correctly refused to pair *"optimistically
updates the status in cache"* with *"the success toast appears"* at 0.43.

---

`.claude/agents/ground-truth-miner.md` drives the whole chain, including the
three-way comparison that matters: what both found, what only the generator
found (gap or padding?), and **what only the team tested** — the most valuable
findings in the project, because they come from people who knew the system.

---

## Test strategy, not just test cases

A case list answers *"what could I test?"* and answers it exhaustively. That is
useful and it is not what a senior QA hands a team. `generate_test_strategy`
produces a different artifact:

- **Risk-ranked criteria** — which acceptance criteria actually matter
- **Placement** — the cheapest level that can detect each failure (static, unit,
  component, contract, integration, e2e, exploratory) and whether to automate it
- **Blast radius** — questions about the wider system that the ticket does not answer
- **Do not write** — tests to skip, each naming what covers it instead
- **Exit criteria** — when testing this feature is done

### The model judges; the code scores

The model supplies three judgements per criterion: impact, likelihood, and
whether a failure would be **silent or loud**. The risk score and the ranking
are computed from those in `src/strategy.py`, never by the model. Models are
inconsistent at arithmetic and will rank 8 above 9; a deterministic score is
reproducible between runs, auditable, and re-tunable without paying for
generation again.

Silent failures carry a 1.5x multiplier. A 500 gets noticed in minutes; quietly
returning the wrong rows reaches a report or another team's database first.
That one weight is usually why the top-ranked criterion is not the obvious one.

### Running it

```bash
# Against a bundled golden case - no files to prepare
python -m src.strategy --golden real_fineract_client_status_filter

# Against your own ticket, placing an existing suite
python -m src.strategy ticket.txt --suite suite.json --out strategy.json
```

One model call. It generates, validates and prints the result, and exits
non-zero when the strategy fails its own checks.

### It is checked the same way the test cases are

```bash
python -m evals.validate_strategy strategy.json --ac ticket.txt
```

Free, offline, no API key. It catches an invented AC number, a **real AC number
with a fabricated quote under it**, a criterion that was never judged, a
rationale that is a label rather than a reason, a blast-radius entry that
asserts instead of asking, and a strategy that routed everything to e2e instead
of choosing. Exits non-zero when the strategy is not clean.

---

## Validating a single suite

The eval harness answers "is the generator good?". This answers the question you
have most days — **is this suite, for this ticket, fit to send?** No golden case, no
API key, no cost:

```bash
python -m evals.validate output/PROJ-123.json --ac ticket.txt --framework v2
```

```
Suite: 58 cases | framework v2 (12-layer frontend/backend split)
Tiers: 41 frontend | 15 backend | 2 cross
AC coverage: 86.0% (6/7)
  Uncovered AC:   AC5
  Invented refs:  TC44 cites AC9
Layers with no cases: SideEffects

Structural issues (1):
  - TC31: tier 'Frontend' does not match layer 'ServerValidation', which is Backend
```

Exits non-zero when anything is wrong, so it can gate a script. If the AC lines are
not numbered `AC1`, `AC2`, coverage reports **unknown** rather than zero — an
unnumbered ticket is a traceability problem, not a coverage failure, and they deserve
different answers.

## Does it actually work?

A generator that produces 60 confident test cases is worthless if nobody has
checked they are good ones. `evals/` scores the 9-layer generator against a golden
set, and the cheap half runs in CI on every push:

```bash
python -m evals.run_evals --no-judge     # deterministic, free, seconds
python -m evals.run_evals                # adds the LLM judge (costs money)
python -m evals.run_evals --cases cancellation_policy_conflict --repeats 3
```

| Score | How | What it proves |
| --- | --- | --- |
| Structural issues | Deterministic | Ids, layers, steps, unexplained ambiguity flags, padding |
| **AC coverage** | Deterministic | **% of AC lines with a test case tracing to them** — the headline number |
| Phantom refs | Deterministic | Cases citing AC lines that do not exist |
| Layer coverage | Deterministic | Required layers that produced nothing |
| Scenario coverage | LLM judge | Whether each expected behaviour was genuinely tested |
| Rubric | LLM judge | Specificity, correctness, non-duplication, layer fidelity |

The golden set is five cases, three synthetic and **two built from real projects**:

- `real_twenty_email_templates` — acceptance criteria quoted verbatim from a closed
  issue on `twentyhq/twenty`. Real tickets are vaguer than invented ones, which is
  exactly what makes them worth testing against.
- `real_formbricks_account_settings` — expected scenarios reverse-engineered from the
  Playwright suite the Formbricks engineers actually merged, so the generator is
  measured against what a working team really chose to test.
- `cancellation_policy_conflict` — a deliberate contradiction between two AC lines,
  to check the generator flags it under Layer 9 rather than quietly picking an answer.

- `real_fineract_client_status_filter` — a real Apache Jira story
  ([FINERACT-3568](https://issues.apache.org/jira/browse/FINERACT-3568)), seven acceptance
  criteria quoted verbatim. It is API-only by design: no user interface at all, which makes
  it the sharpest test of whether v2's backend layers earn their keep against v1's single
  `Integration` layer. A suite that invents interface cases for an API endpoint is padding.

Add your own real case from any public issue or public Jira:

```bash
python -m evals.fetch_github_issue https://github.com/owner/repo/issues/123
python -m evals.fetch_jira_issue https://issues.apache.org/jira/browse/FINERACT-3568
```

CI runs the deterministic checks only: no API key, no cost.

## Project tooling (`.claude/`)

The workflow is reproducible for anyone who clones this, not just for whoever
remembers the right prompt:

- **`skills/requirements-to-coverage`** — the full transcript-to-attachment chain,
  including the parts that decide output quality (number the AC lines, always fetch
  the mockups, read Layer 9 first, measure before attaching).
- **`skills/test-suite-council`** — convenes five specialist reviewers in parallel
  and synthesizes one prioritized report.
- **`skills/generator-evals`** — running and interpreting the harness above.
- **`agents/`** — the five reviewers: coverage gaps, automation readiness,
  accessibility (WCAG 2.2 AA), security, and ambiguity.
- **`hooks/block-secret-commit.sh`** — refuses any commit that stages `.env`,
  generated output or key material, by inspecting the staged tree rather than
  trusting `.gitignore`.

See [`STUDY.md`](./STUDY.md) for how this codebase maps onto the Claude Certified
Developer exam domains.

## Quick start

```bash
git clone https://github.com/GoroJR/agentic-qa-mcp.git
cd agentic-qa-mcp
```

Then run the setup script for your platform. It finds a suitable Python, creates
a virtualenv, installs everything, creates `.env` from the example, and proves
the install by running the offline test suite. It is idempotent, so re-running
it is safe, and it never overwrites an existing `.env`.

**Windows**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

**macOS / Linux**

```bash
./scripts/setup.sh
```

Options: `-SkipTests` / `--no-tests` to skip verification, `-Force` / `--force`
to rebuild the virtualenv.

If the script reports no usable Python on Windows, a bare `python` there is
often the Microsoft Store alias rather than an interpreter — it prints an advert
and exits. Install Python from
[python.org](https://www.python.org/downloads/windows/) with *Add python.exe to
PATH* ticked, or turn the alias off under *Settings → Apps → Advanced app
settings → App execution aliases*, then open a new terminal.

### Credentials

Setup creates `.env` from `.env.example`. Fill in the real values:

```
ANTHROPIC_API_KEY=sk-ant-...
ATLASSIAN_EMAIL=your-email@example.com
ATLASSIAN_API_TOKEN=ATATT...
ATLASSIAN_SITE=yoursite.atlassian.net
CLAUDE_MODEL=claude-sonnet-5-6
DEFAULT_EXPORT_DIR=./output
```

- Anthropic key: <https://platform.claude.com/settings/keys>
- Atlassian token: <https://id.atlassian.com/manage-profile/security/api-tokens>

Only `ANTHROPIC_API_KEY` is needed to run the evals; the Atlassian values are
for the Jira tools. The setup script reports whether a key is set, still the
placeholder, or empty — it never reads, prints or transmits the value, and the
`.claude/hooks/block-secret-commit.sh` hook refuses any commit that stages
`.env`.

Register the MCP server with Claude Code (project scope):

```bash
claude mcp add agentic-qa --scope project -- python -m src.server
claude mcp list   # should show: agentic-qa ✓ Connected
```

Then in Claude Code:

> *Read Jira ticket KAN-7 with images using the agentic-qa tools, generate 9-layer test cases, export to Excel, and attach back to the ticket.*

---

## Engineering details worth noting

A few real-world LLM/integration lessons baked into this code:

- **ADF flattening** — Jira v3 returns rich content as nested Atlassian Document Format JSON. The `_flatten_adf()` walker recursively reduces it to plain text while preserving bullets and line breaks. Most "Jira integration" tutorials skip this and break on real tickets.
- **STDIO discipline** — MCP servers communicate over stdin/stdout using JSON-RPC. A single stray `print()` to stdout corrupts the entire protocol. Every status message in this codebase routes to `sys.stderr` explicitly.
- **Defensive JSON parsing** — even with explicit "no markdown fences" instructions, LLMs occasionally wrap their JSON output in code fences. The parser strips them before `json.loads()`.
- **Caching the LLM output** — `generate_qa_test_cases` writes its result to a JSON file under `output/.cache/` so the export and attach tools downstream can reuse it without re-paying for another LLM call.
- **Image resizing for vision token control** — attached mockups larger than 1568px on the long side are downsized in-place via Pillow before being base64-encoded as vision blocks. Keeps cost predictable on screenshot-heavy tickets.
- **Model swappability** — `CLAUDE_MODEL` env var lets you swap between `claude-sonnet-5-6` (~$0.05/ticket, demo quality) and `claude-haiku-5-5` (~$0.001/ticket, prompt-tuning).

---

## Compatible clients

This MCP server speaks the standard Model Context Protocol — it works with any compliant client:

- ✅ **Claude Code** (tested — production demo, VS Code extension + standalone CLI)
- ✅ **Claude Desktop** (via `claude_desktop_config.json` — same JSON shape as `.mcp.json`)
- ✅ **Cline / Roo Code** (via their MCP settings file)
- ✅ **Cursor** (via `~/.cursor/mcp.json`)

The server is client-agnostic by design. Same code, same tools, different chat surface.

---

## Limitations and quality roadmap

This is a working agent, not a production-ready system. Honest limitations:

**1. No formal evaluation suite yet.**
The tool currently has no automated way to measure hallucination rate, coverage recall, or output stability across runs. I review outputs manually. A proper eval harness is the next major milestone.

**2. Outputs are non-deterministic.**
Same input on Monday may produce a different test set on Friday. The structural template stays consistent (9 layers, schema), but individual test cases vary. This is normal LLM behavior — fixing it requires golden-dataset regression tests, not prompt engineering.

**3. Vision grounding is opportunistic, not enforced.**
The agent tries to base UI/Field tests on visible mockup elements, but there's no automated check that every Mockup-derived test case actually references an element present in the image. A vision-eval scorer is needed.

**4. Single-language dependency.**
The system prompts and example outputs are English-first. Spanish/multilingual transcripts mostly work but haven't been measured. Edge cases like mixed-language refinement calls (a common reality in LATAM consulting) are unvalidated.

**5. No audit logging.**
Tool invocations aren't logged. For any real enterprise use, every call needs a per-user audit trail with inputs, outputs, and timestamps.

**6. No per-user credentials.**
A single `.env` holds all secrets. Multi-user use requires OS keychain integration or a proper secrets backend.

**7. Single Jira project assumption (`KAN`).**
Hardcoded project key in some tools. Easy fix, not yet done.

### Quality roadmap (v5+)

- **v5 — Eval harness.** Build a golden dataset of 20 hand-validated tickets. Run all of them through the pipeline weekly. Track coverage recall, hallucination rate, AC-attribution accuracy, and ambiguity flag precision. This is where I cross from "Agentic QA" into "LLM Quality Engineer" practice — the discipline of measuring AI output quality with structured evals.
- **v6 — LLM-as-judge scoring.** Add a second Claude call that grades each generated test case on rubrics (specificity, AC grounding, no-hallucination, executability). Surface low-scoring cases for human review before export.
- **v7 — Webhook integration.** Jira webhook → FastAPI endpoint → agent runs automatically on ticket create. Slack notification on completion.
- **v8 — qTest / TestRail uploader.** Skip Excel as the delivery format and write directly into test management tools via their APIs.
- **v9 — Multi-user, audit-logged version** suitable for an internal pilot. Per-user credentials, structured audit logs, cost caps.

---

## Why this matters

Test case design is the highest-leverage task in QA — and one of the most automatable with LLMs when done right. This project demonstrates a working agentic workflow that integrates a real ticket system, a real test design framework, real vision-grounded reasoning, and a real delivery format. Not a toy demo.

The compression isn't magic. The flow that used to take a refinement call + 4 hours of test design + review + upload now takes a refinement call + 3 minutes of agent runtime + 45 minutes of human review. The agent doesn't replace the tester — it replaces the *mechanical 95%* of the work, leaving the judgment work to humans.

---

## Roadmap (shipped + planned)

- [x] **v1** — CLI tool: AC text → test case JSON ([agentic-qa-journey](https://github.com/GoroJR/agentic-qa-journey))
- [x] **v2** — MCP server: Jira ticket → 9-layer test cases → Excel → attach back to ticket
- [x] **v3** — Zoom transcript → extracted Acceptance Criteria → Jira ticket created → tests generated → attached
- [x] **v4** — Vision: read attached UI mockups from Jira tickets, ground UI/Field test cases in what's visible
- [ ] **v5** — Eval harness: golden dataset + automated regression scoring (the discipline shift toward LLM Quality Engineering)
- [ ] **v6** — LLM-as-judge scoring of generated tests
- [ ] **v7** — Jira webhook integration for automatic pipeline trigger
- [ ] **v8** — Direct qTest / TestRail uploader
- [ ] **v9** — Multi-user, audit-logged enterprise-ready version

---

## Author

**Erick Rodrigo Jimenez** — QA Automation Engineer pivoting into Agentic QA / LLM Quality Engineering
[LinkedIn](https://linkedin.com/in/erickrodrigoja) · [GitHub](https://github.com/GoroJR)