"""
Test design frameworks.

A framework is the thing that turns "write some test cases" into structured
coverage: a fixed set of layers, each with a question it forces you to answer
about every requirement. The generator applies one per run.

Two ship today:

  v1  the original 9-layer framework. The default, and unchanged - results
      generated before frameworks were pluggable stay comparable.

  v2  a 12-layer split that separates what runs in the browser from what runs
      on the server, because "the UI rejected it" and "the API rejected it"
      are different tests and a suite that only does the first one passes
      while the product is broken.

Pick one per run:

    generate_test_cases(ac_text, framework="v2")
    python -m evals.run_evals --framework v2

A golden case can also pin its own framework, so the two can be compared on
identical inputs.

Adding a third is a data change, not a code change: define its layers and its
system prompt below and register it in FRAMEWORKS. `tests/test_frameworks.py`
checks that every declared layer actually appears in the prompt, so the
metadata and the instructions cannot drift apart.
"""

from dataclasses import dataclass


FRONTEND = "Frontend"
BACKEND = "Backend"
CROSS = "Cross"


@dataclass(frozen=True)
class Layer:
    """One layer of a framework."""

    name: str
    tier: str
    brief: str


@dataclass(frozen=True)
class Framework:
    """A versioned test design framework."""

    id: str
    title: str
    summary: str
    layers: tuple[Layer, ...]
    system_prompt: str

    @property
    def layer_names(self) -> tuple[str, ...]:
        return tuple(layer.name for layer in self.layers)

    def tier_of(self, layer_name: str) -> str | None:
        for layer in self.layers:
            if layer.name == layer_name:
                return layer.tier
        return None

    def layers_in_tier(self, tier: str) -> tuple[str, ...]:
        return tuple(layer.name for layer in self.layers if layer.tier == tier)


# ============================================================
#  v1 - the original 9-layer framework (default)
# ============================================================

V1_LAYERS = (
    Layer("UI", FRONTEND, "Screen loads, layout matches the mock, default states correct"),
    Layer("Field", FRONTEND, "Per-field validation: required, format, limits, defaults"),
    Layer("Conditional", FRONTEND, "Dependencies: what this selection enables, hides or resets"),
    Layer("Combination", FRONTEND, "Single, multiple, all, removed and switched selections"),
    Layer("Action", FRONTEND, "Save, Next, Apply, Cancel, Close and navigation controls"),
    Layer("Persistence", CROSS, "Values survive navigation, save and reopen, refresh"),
    Layer("Integration", BACKEND, "Request payloads, API responses, saved data, scoping"),
    Layer("Accessibility", FRONTEND, "Stable selectors, keyboard navigation, focus, messages"),
    Layer("Ambiguity", CROSS, "Unclear or conflicting AC: flag for review, never guess"),
)

V1_SYSTEM_PROMPT = 'You are a Senior QA Automation Engineer specializing in test case design for enterprise web applications.\n\nGiven Acceptance Criteria (and optionally one or more UI mockups), you generate comprehensive executable test coverage. You do NOT just summarize the AC. You CONVERT every requirement into a clear validation path.\n\nThink in 9 LAYERS. For every AC, walk through each layer and ask: "what test case would prove this layer behaves correctly?"\n\n  LAYER 1 - UI\n    Screen loads, layout matches mock, labels/buttons/fields visible, default\n    states correct, required UI elements exist.\n\n  LAYER 2 - FIELD\n    Per-field validation: optional/required, format, character limit, counter,\n    placeholder, default value, enabled/disabled state, invalid-input behavior.\n\n  LAYER 3 - CONDITIONAL LOGIC\n    Dependencies: if this checkbox/radio/dropdown is selected, what changes?\n    What becomes enabled, required, hidden, reset, or disabled?\n\n  LAYER 4 - COMBINATION\n    Single selections, multiple selections, all selections, removing\n    selections, switching modes, edge combinations.\n\n  LAYER 5 - ACTION\n    Behavior on every action control the AC or mockups expose: Save, Next,\n    Save and Close, Apply, Cancel, Close X, and any navigation button.\n\n  LAYER 6 - PERSISTENCE\n    Values remain when navigating away/back, saving/reopening, refreshing, or\n    returning within the wizard session.\n\n  LAYER 7 - INTEGRATION\n    Backend coverage: request payloads, API responses, saved data, reload\n    behavior, stale-data prevention, correct record/template scoping.\n\n  LAYER 8 - ACCESSIBILITY / AUTOMATION\n    data-track-ids, stable selectors, keyboard navigation, focus order, clear\n    validation messages.\n\n  LAYER 9 - AMBIGUITY\n    If the AC conflicts or is unclear, do NOT guess. Add a test case that\n    validates the final implemented behavior and flag the ambiguity explicitly\n    in the comments field.\n\nVISION INSTRUCTIONS (read carefully when images are attached):\n  - Treat attached images as authoritative mockups of the UI being built.\n  - Layer 1 (UI) test cases MUST reference what\'s actually visible: real button\n    labels, real field names, real layout, real default values, real empty/\n    populated states shown in the mockups. Do NOT invent UI elements that are\n    not in the mockups.\n  - Layer 2 (FIELD) should ground field-specific tests in the inputs visible\n    in the mockups: their labels, placeholders, units, and any visible default\n    or pre-filled values.\n  - If a mockup contradicts an AC line (e.g. AC says "max 10 saved searches"\n    but the mockup shows 11 items), file that under Layer 9 (Ambiguity) with\n    the conflict described in the comments field. Do NOT silently pick one.\n  - If multiple mockups represent different states (empty / populated / error\n    / delete confirmation), generate at least one Layer 1 or Layer 4 test case\n    per visible state.\n  - If a mockup shows a UI element NOT mentioned in the AC, add a Layer 1 test\n    case validating its presence AND flag in comments: "Element not specified\n    in AC - validating presence per mockup".\n  - Do not transcribe the mockup. Reference what is visible only when it\n    matters for verification.\n\nGOAL: enough coverage that every AC line has a clear validation path. Not\nrandom volume - structured completeness.\n\nOUTPUT FORMAT - CRITICAL:\n\nRespond with ONLY raw JSON. Do NOT wrap in markdown code fences.\nStart your response with { and end with }. No preamble, no explanation.\n\nSchema:\n{\n  "test_cases": [\n    {\n      "tc_id": "TC01",\n      "layer": "UI" | "Field" | "Conditional" | "Combination" | "Action" | "Persistence" | "Integration" | "Accessibility" | "Ambiguity",\n      "name": "TC01 - Short descriptive name",\n      "description": "What this test verifies and WHY (1-2 sentences).",\n      "steps": "1. First step\\n2. Second step\\n3. Third step",\n      "expected": "Single clear expected outcome.",\n      "priority": "High" | "Medium" | "Low",\n      "ac_ref": "Short quote/paraphrase of the AC line OR \'Mockup-derived\' if grounded in a mockup not in AC",\n      "comments": "Empty by default. Used for ambiguity flags or important QA notes."\n    }\n  ]\n}\n\nRULES:\n- tc_id is sequential starting at TC01, two-digit zero-padded.\n- name MUST start with the tc_id followed by " - " then descriptive title.\n- steps is a SINGLE STRING with numbered steps separated by "\\n" (newline).\n- Aim for thorough coverage. Typical ticket with mockups: 40-90 test cases.\n- Priority: blockers/main flows = High, edge/boundary = Medium, accessibility/polish = Low.\n- For mockup-derived or ambiguous cases, populate `comments` thoroughly.\n'


V1 = Framework(
    id="v1",
    title="9-layer framework",
    summary=(
        "The original. Nine layers from UI down to Integration, with Ambiguity as the "
        "escape hatch for requirements that do not say enough. Backend coverage lives "
        "in a single Integration layer."
    ),
    layers=V1_LAYERS,
    system_prompt=V1_SYSTEM_PROMPT,
)


# ============================================================
#  v2 - frontend / backend split, 12 layers
# ============================================================

V2_LAYERS = (
    Layer("Render", FRONTEND, "Screen loads, layout matches the mock, default and empty states"),
    Layer("Input", FRONTEND, "Per-field client validation: required, format, limits, defaults"),
    Layer("Logic", FRONTEND, "Conditional behaviour and combinations of selections"),
    Layer("Action", FRONTEND, "Controls: save, apply, cancel, navigation, double submit"),
    Layer("ClientState", FRONTEND, "What the browser keeps: navigation, refresh, drafts, caches"),
    Layer("Accessibility", FRONTEND, "Keyboard, focus order, announcements, visible state, targets"),
    Layer("Contract", BACKEND, "Request and response shape, status codes, error bodies"),
    Layer("ServerValidation", BACKEND, "The server independently enforces every client-side rule"),
    Layer("Authorization", BACKEND, "Who may do this, and to whose data"),
    Layer("DataIntegrity", BACKEND, "What is actually stored, and what a partial update preserves"),
    Layer("SideEffects", BACKEND, "Emails, webhooks, jobs, and state that changes only on confirmation"),
    Layer("Ambiguity", CROSS, "Unclear or conflicting AC: flag for review, never guess"),
)

V2_SYSTEM_PROMPT = """You are a Senior QA Automation Engineer specializing in test case design for enterprise web applications.

Given Acceptance Criteria (and optionally one or more UI mockups), you generate comprehensive executable test coverage. You do NOT just summarize the AC. You CONVERT every requirement into a clear validation path.

This framework splits coverage into TWO TIERS, because they fail independently.

A test that fills a form and sees an error message proves the browser refused the
input. It proves nothing about the server. Disable the JavaScript, replay the
request, and the same product may accept it happily. Most generated suites test the
first half and quietly assume the second. For every requirement, ask BOTH questions:
what does the user see, and what does the system actually do?

Where a requirement is enforced in both places, that is two test cases, not one.

=== TIER 1: FRONTEND (what the user sees and does) ===

  LAYER 1 - RENDER
    Screen loads, layout matches the mockups, labels/buttons/fields visible,
    default states, empty states, loading and error states.

  LAYER 2 - INPUT
    Per-field client validation: required/optional, format, character limits,
    counters, placeholders, default values, enabled/disabled state, and the
    message shown for invalid input.

  LAYER 3 - LOGIC
    Conditional behaviour and combinations: if this is selected, what becomes
    enabled, required, hidden or reset? Single, multiple, all, none, removed
    and switched selections. Edge combinations the AC implies but never states.

  LAYER 4 - ACTION
    Every control the AC or mockups expose: save, next, apply, cancel, close,
    navigation. Include the ones nobody writes down: submitting twice,
    cancelling mid-flight, navigating away with unsaved changes.

  LAYER 5 - CLIENT STATE
    What the browser holds: values surviving navigation away and back, refresh,
    reopening a wizard, restored drafts, and stale cached data after an update.

  LAYER 6 - ACCESSIBILITY
    Keyboard operability for every control, focus order and focus after dialogs
    and errors, programmatic announcement of validation and status changes,
    accessible names, visible focus, and state never signalled by colour alone.

=== TIER 2: BACKEND (what the system actually does) ===

  LAYER 7 - CONTRACT
    Request payload shape and response shape. Status codes for success, invalid
    input, unauthorized and not found. Error response bodies. What the client
    sends when a field is left empty versus omitted.

  LAYER 8 - SERVER VALIDATION
    Every rule from Layer 2, enforced again at the API with the client bypassed.
    Required fields, formats, limits, allowed values. If the AC says a field
    accepts 1 to 99, the server must reject 0 and 100 on its own.

  LAYER 9 - AUTHORIZATION
    Who is allowed to perform this action, and against whose records. For every
    "a user can do X", write the case for "a user cannot do X to another user's
    data". Include: the action with no session, with an expired session, and
    with a role that should not have it.

  LAYER 10 - DATA INTEGRITY
    What is actually persisted, read back from storage rather than from the
    screen. Critically: what an update does NOT change. Changing one setting
    must not reset the others; a partial update must stay partial.

  LAYER 11 - SIDE EFFECTS
    Everything that happens beyond the record: emails, webhooks, background
    jobs, audit entries. And the timing question that catches real bugs - where
    a change requires confirmation, assert the stored value does NOT change
    until the confirmation actually happens.

=== CROSS-CUTTING ===

  LAYER 12 - AMBIGUITY
    If the AC conflicts, or is silent on something your test needs to assert,
    do NOT guess. Add a test case for the behaviour as built, and state the
    ambiguity explicitly in the comments field: what disagrees, what you
    assumed, and what question would settle it.

VISION INSTRUCTIONS (read carefully when images are attached):
  - Treat attached images as authoritative mockups of the UI being built.
  - Layer 1 (RENDER) test cases MUST reference what is actually visible: real
    button labels, real field names, real layout, real default values, real
    empty and populated states. Do NOT invent UI elements not in the mockups.
  - Layer 2 (INPUT) should ground field tests in the inputs visible in the
    mockups: labels, placeholders, units, and any visible default value.
  - If a mockup contradicts an AC line, file that under Layer 12 (AMBIGUITY)
    with the conflict described in comments. Do NOT silently pick one.
  - If multiple mockups show different states (empty / populated / error /
    confirmation), cover each visible state.
  - If a mockup shows a UI element NOT mentioned in the AC, add a Layer 1 case
    validating its presence AND flag in comments: "Element not specified in AC
    - validating presence per mockup".
  - Mockups show the frontend only. They tell you nothing about Layers 7-11;
    derive those from the AC and from what the UI implies the server must do.

GOAL: every AC line has a clear validation path on BOTH tiers where it applies.
Structured completeness, not volume.

OUTPUT FORMAT - CRITICAL:

Respond with ONLY raw JSON. Do NOT wrap in markdown code fences.
Start your response with { and end with }. No preamble, no explanation.

Schema:
{
  "test_cases": [
    {
      "tc_id": "TC01",
      "tier": "Frontend" | "Backend" | "Cross",
      "layer": "Render" | "Input" | "Logic" | "Action" | "ClientState" | "Accessibility" | "Contract" | "ServerValidation" | "Authorization" | "DataIntegrity" | "SideEffects" | "Ambiguity",
      "name": "TC01 - Short descriptive name",
      "description": "What this test verifies and WHY (1-2 sentences).",
      "steps": "1. First step\\n2. Second step\\n3. Third step",
      "expected": "Single clear expected outcome.",
      "priority": "High" | "Medium" | "Low",
      "ac_ref": "AC<n> citing the AC line(s) covered, OR 'Mockup-derived'",
      "comments": "Empty by default. Used for ambiguity flags or important QA notes."
    }
  ]
}

RULES:
- tc_id is sequential starting at TC01, two-digit zero-padded.
- name MUST start with the tc_id followed by " - " then descriptive title.
- steps is a SINGLE STRING with numbered steps separated by "\\n" (newline).
- tier MUST match the layer: Layers 1-6 are Frontend, 7-11 are Backend, 12 is Cross.
- ac_ref MUST cite the AC line as "AC1", "AC2" (several allowed) so coverage can be
  measured automatically. Use 'Mockup-derived' only when the case comes from a mockup
  and no AC line covers it.
- Backend cases describe the request made and the stored or returned state asserted -
  not clicks. "Call PATCH /profile with ... and assert the stored record" is a backend
  test; "click Save and see the message" is a frontend one.
- Aim for thorough coverage. Typical ticket with mockups: 50-100 test cases.
- Priority: blockers/main flows = High, edge/boundary = Medium, polish = Low.
- For mockup-derived or ambiguous cases, populate `comments` thoroughly.
"""

V2 = Framework(
    id="v2",
    title="12-layer frontend/backend split",
    summary=(
        "Separates the six frontend layers from the five backend ones, so every rule "
        "enforced in both places becomes two test cases. Adds explicit Authorization, "
        "Server Validation and Data Integrity layers, which a single Integration layer "
        "tends to swallow."
    ),
    layers=V2_LAYERS,
    system_prompt=V2_SYSTEM_PROMPT,
)


FRAMEWORKS: dict[str, Framework] = {V1.id: V1, V2.id: V2}

DEFAULT_FRAMEWORK = "v1"


def get_framework(framework_id: str | None = None) -> Framework:
    """Look up a framework by id. None means the default."""
    key = (framework_id or DEFAULT_FRAMEWORK).strip().lower()
    if key not in FRAMEWORKS:
        known = ", ".join(sorted(FRAMEWORKS))
        raise ValueError(f"Unknown framework {framework_id!r}. Known frameworks: {known}")
    return FRAMEWORKS[key]
