# Claude Certified Developer — study plan, mapped to this repo

The fastest way to study for this exam is to notice how much of it you have already
built. This file maps the exam's domains onto code in this repository, so revision
means re-reading your own work rather than starting from a textbook.

> **Verify the exam details before planning around them.** Everything in the
> "Exam shape" section below comes from third-party guides that disagree with each
> other, not from Anthropic. The official exam guide and the Claude Partner Network
> are the only authoritative sources. Two things to confirm first:
>
> 1. **Eligibility.** Multiple sources say registration is limited to employees of
>    Claude Partner Network organizations, using a company email. Check whether your
>    employer qualifies before anything else — it decides whether this is a plan or
>    a wish.
> 2. **Exam version.** A revised Developer – Foundations exam reportedly took effect
>    7 December 2026, with a different blueprint from the one most guides describe.

## Exam shape (unverified — confirm against the official guide)

| | |
| --- | --- |
| Certification | Claude Certified Developer – Foundations (CCDV-F) |
| Price | ~$125 per attempt, before any partner discount |
| Duration | 120 minutes |
| Questions | Disputed: 53 or 70 (one source says 60 scored + 10 unscored) |
| Pass mark | 720 / 1000 |
| Delivery | Proctored via Pearson VUE |
| Badge | Credly |
| Validity | 12 months |

There is also a Developer – Professional (CCDV-P, ~$175) aimed at operating Claude
applications in production at scale. Foundations first.

## Domains, and where you have already built them

Weightings are from third-party guides and conflict with each other — treat the
ordering as rough, not exact.

### Applications and Integration (~20%, possibly much higher)

The largest domain, and the one this repo is made of.

- `src/jira_client.py` — Atlassian REST v3, API-token Basic Auth, ADF flattening,
  attachment upload. Integration against a real third-party API with real auth.
- `src/server.py` — the integration surface itself: eight tools, chained by the model.
- `src/exporter.py` — producing an artifact another system consumes.

**Revise by answering:** why is ADF flattened before it reaches the model? What
happens to the chain when `attach_to_jira` fails after `export_test_cases` succeeded?

### Agents and Workflows (~17%)

- The whole point of the MCP server: one natural-language prompt, eight tools, no
  per-step human instruction. That is an agentic workflow, not a script.
- `.claude/agents/` — five specialist subagents with scoped tools.
- `.claude/skills/test-suite-council/SKILL.md` — multi-agent fan-out and synthesis.

**Revise by answering:** when is a subagent the right unit of work rather than a
longer prompt? What does the council pattern buy that one careful review pass does
not? (The skill explains it — the answer is attention drift.)

### Prompt and Context Engineering (~15%)

- `src/test_generator.py` — the 9-layer system prompt. Note what it does: it gives
  the model a *framework to apply* rather than a task to complete.
- The vision instructions, which tell the model how to weigh an image against text
  when they conflict.
- `MAX_IMAGES_PER_CALL = 5` — a deliberate context budget.

**Revise by answering:** why does the prompt say "do NOT just summarize the AC"?
What failure is that sentence preventing? Why does Layer 9 instruct the model to
flag rather than guess, and what would the output look like without it?

### Model Selection and Optimization (~12%)

- `CLAUDE_MODEL` env var and `DEFAULT_MODEL` — swappable models by design.
- `python -m evals.run_evals --generator-model claude-haiku-5-5 --no-judge` — the
  actual way to answer "is the cheap model good enough for this task?"
- Image resizing before vision calls, to bound token cost.

**Revise by answering:** on what evidence would you move this project from Sonnet to
Haiku? What would you measure, and what drop would you accept for the cost saving?
Run it and find out — that answer is worth more in an interview than a definition.

### Tools and MCP (~10%)

- `src/server.py` — FastMCP, JSON-RPC over STDIO, `@mcp.tool()` registration.
- `.mcp.json` — server configuration and transport.
- The comment at the top of `server.py`: **never print to stdout on a STDIO server.**
  That is a real MCP constraint and exactly the kind of thing an exam asks about.

**Revise by answering:** why does STDIO transport make stdout sacred? What does a
tool's docstring do that its function signature does not? When would you choose
STDIO over HTTP transport?

### Eval, Testing and Debugging (~10%)

The domain you were weakest on a week ago and are now strongest on.

- `evals/checks.py` — deterministic checks, free, in CI.
- `evals/coverage.py` — AC traceability, including phantom-ref detection.
- `evals/judge.py` — LLM-as-judge, with the critical detail that scenario coverage
  is scored against the golden ids rather than the judge's own tally.
- `evals/golden/cancellation_policy_conflict.json` — a deliberate contradiction,
  to test that the generator flags instead of guessing.

**Revise by answering:** why can a judge not be trusted to count its own coverage?
What can deterministic checks prove that a judge cannot, and vice versa? Why does CI
run the free checks only?

### Claude Code (~8%)

- `.claude/agents/`, `.claude/skills/`, `.claude/hooks/`, `.claude/settings.json`.
- `.claude/hooks/block-secret-commit.sh` — a PreToolUse hook that inspects the
  staged tree and exits 2 to block.

**Revise by answering:** what is the difference between a skill, a subagent and a
hook — and which problem does each solve? Why does a hook check staged files rather
than trusting `.gitignore`?

### Security and Safety (~8%)

- `.env` discipline, `.env.example`, the commit hook.
- `.claude/agents/security-coverage-reviewer.md` — note it reviews for *missing
  tests*, not for exploits. That distinction is the domain.
- The README's standing warning: personal credentials, synthetic data, not
  enterprise-cleared.

**Revise by answering:** what is the risk of pointing this server at a client's live
Jira? What would a security review want changed first?

## A four-week plan

**Week 1 — settle eligibility, then read your own code.** Confirm whether you can
register at all. Then work through the domains above, answering each "revise by
answering" question out loud. If one is hard, that is the gap.

**Week 2 — close the two weakest domains by building.** Likely candidates: add a
real public Jira ticket to the golden set (Applications and Integration, Eval), and
run the Haiku-vs-Sonnet comparison properly (Model Selection). Building beats
reading, and both leave an artifact.

**Week 3 — official material.** Work through Anthropic's own prep for whichever
blueprint is current. By now you are checking your understanding, not forming it.

**Week 4 — practice questions and gaps.** Third-party practice exams exist on Udemy
and elsewhere; treat their blueprints as approximate.

## Glossary

Terms worth being able to define cold, each with where it lives here.

| Term | What it means | Where in this repo |
| --- | --- | --- |
| **MCP** | Model Context Protocol: a standard for exposing tools and data to a model | `src/server.py` |
| **STDIO transport** | MCP over stdin/stdout — hence stdout carries protocol, never logs | `_log()` writes to stderr |
| **JSON-RPC** | The request/response format MCP speaks | FastMCP handles it |
| **Tool definition** | Name, description and schema that tell the model when and how to call | `@mcp.tool()` docstrings |
| **System prompt** | Standing instructions framing every turn | `SYSTEM_PROMPT` |
| **Structured output** | Constraining a response to a schema | `messages.parse(output_format=...)` in `judge.py` |
| **Vision / multimodal** | Images as input content blocks | `_read_image_as_block()` |
| **Context budget** | Deliberately bounding tokens per call | `MAX_IMAGES_PER_CALL` |
| **Golden set** | Fixed inputs with known-good expectations | `evals/golden/` |
| **LLM-as-judge** | A model scoring another model's output | `evals/judge.py` |
| **Deterministic check** | A rule-based assertion needing no model | `evals/checks.py` |
| **Agentic workflow** | The model choosing and chaining tools toward a goal | the 8-tool chain |
| **Subagent** | A scoped agent with its own prompt and tools | `.claude/agents/` |
| **Skill** | Instructions loaded when a task matches | `.claude/skills/` |
| **Hook** | Deterministic code on a tool-call lifecycle event | `.claude/hooks/` |
| **Progressive disclosure** | Load detail only when needed | skills keep detail in the body |
| **Traceability** | Linking a test back to the requirement | `ac_ref`, `evals/coverage.py` |

## Sources

Third-party, conflicting, and no substitute for the official exam guide:
[claude.com certifications blog](https://www.claude.com/blog/four-role-based-claude-certifications) ·
[Partner Academy FAQ](https://anthropic-partners.skilljar.com/page/faq-certifications) ·
[Pearson VUE](https://www.pearsonvue.com/us/en/anthropic.html) ·
[trainingcamp.com](https://trainingcamp.com/articles/claude-certifications-explained-all-four-anthropic-exams-costs-and-who-can-take-them/) ·
[findskill.ai](https://findskill.ai/blog/claude-certified-developer-exam-cost-format-domains/)
