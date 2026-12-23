"""
Test case generator with vision support (v4) and pluggable frameworks (v5).

The test design framework - how many layers, and what each one forces you to
ask - is selected per call. `v1` is the original 9 layers and stays the
default, so existing behaviour and past results are unchanged. `v2` splits
frontend from backend. See `src/frameworks.py`.

Now accepts a list of local image paths. When images are provided, they are
encoded inline as base64 vision blocks alongside the AC text. The system prompt
instructs Claude to ground UI-layer test cases in what is actually visible in
the mockups, and to flag conflicts between mockups and AC as Ambiguity.

Public functions:
- generate_test_cases(ac_text, image_paths=None, model=None)
- count_by_layer(result)
"""

import os
import sys
import json
import base64
import mimetypes
from anthropic import Anthropic

from src.frameworks import DEFAULT_FRAMEWORK, get_framework
from src.response_text import extract_text, strip_code_fence


DEFAULT_MODEL = "claude-sonnet-5-6"


# Hard cap on images per call to keep token cost bounded.
MAX_IMAGES_PER_CALL = 5


# Kept as a module-level name for backwards compatibility: this is v1's prompt.
# New code should go through get_framework(...).system_prompt instead.
SYSTEM_PROMPT = get_framework("v1").system_prompt


def _read_image_as_block(path: str) -> dict:
    """
    Read a local image file and return it as an Anthropic vision content block.
    """
    with open(path, "rb") as f:
        raw = f.read()
    encoded = base64.standard_b64encode(raw).decode("ascii")
    mime_guess, _ = mimetypes.guess_type(path)
    if not mime_guess or not mime_guess.startswith("image/"):
        mime_guess = "image/png"
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": mime_guess,
            "data": encoded,
        },
    }


def generate_test_cases_with_usage(
    ac_text: str,
    image_paths: list[str] | None = None,
    model: str | None = None,
    framework: str | None = None,
) -> tuple[dict, object]:
    """Generate a suite AND return the token usage that produced it.

    Generation was the only unmeasured call in the project: the judge recorded
    its tokens and cost, the generator - the expensive half, because thinking
    is billed as output and cannot be switched off on current models - recorded
    nothing. So nobody could say what a run had actually cost, only what it was
    estimated to cost.

    generate_test_cases() below keeps the original dict-only contract, so the
    MCP server and every other caller are untouched.

    Call Claude with a test design framework + optional UI mockups.

    Args:
        ac_text: Plain-text acceptance criteria (typically the ticket description).
        image_paths: Optional list of local file paths to UI mockup images.
                     PNG, JPG, GIF, WEBP supported. Capped at MAX_IMAGES_PER_CALL.
        model: Override the model. If None, reads CLAUDE_MODEL from env.
        framework: "v1" (9 layers, default) or "v2" (12 layers, frontend/backend
                   split). If None, reads QA_FRAMEWORK from env, else v1.

    Returns:
        {"test_cases": [...]}
    """
    if not ac_text or not ac_text.strip():
        raise ValueError("ac_text is empty")

    chosen_model = model or os.environ.get("CLAUDE_MODEL", "").strip() or DEFAULT_MODEL
    chosen_framework = get_framework(
        framework or os.environ.get("QA_FRAMEWORK", "").strip() or DEFAULT_FRAMEWORK
    )
    n_layers = len(chosen_framework.layers)

    # Build the multimodal user message
    user_content: list[dict] = []

    if image_paths:
        used_paths = image_paths[:MAX_IMAGES_PER_CALL]
        for path in used_paths:
            if not os.path.exists(path):
                # Skip missing files instead of erroring - log to stderr for visibility
                print(f"[test_generator] WARNING: image not found, skipping: {path}",
                      file=sys.stderr)
                continue
            user_content.append(_read_image_as_block(path))

        if len(image_paths) > MAX_IMAGES_PER_CALL:
            note = (f"\n\n(Note: {len(image_paths)} mockups provided; the first "
                    f"{MAX_IMAGES_PER_CALL} are shown above. Generate coverage for the "
                    f"visible states; flag in comments that additional mockups exist.)")
        else:
            note = ""

        user_content.append({
            "type": "text",
            "text": (
                f"Generate the {n_layers}-layer test case set for the following ticket. "
                f"Ground UI-layer cases in the mockups above when relevant.{note}\n\n"
                f"---TICKET CONTENT---\n{ac_text}\n---END TICKET---"
            ),
        })
    else:
        # Text-only path (v3 behavior)
        user_content.append({
            "type": "text",
            "text": (
                f"Generate the {n_layers}-layer test case set for the following ticket.\n\n"
                f"---TICKET CONTENT---\n{ac_text}\n---END TICKET---"
            ),
        })

    client = Anthropic()
    # Streaming, with room to work. Two reasons, both learned the hard way:
    #
    #  - A full layered suite is long output, and on current models the
    #    thinking tokens count against max_tokens too. At 16000 a large
    #    ticket can stop mid-object, which surfaces as "invalid JSON".
    #  - The SDK needs streaming for a max_tokens this size, or a long
    #    generation can trip the HTTP request timeout.
    #
    # get_final_message() assembles the whole response, so everything
    # downstream sees the same Message object a non-streaming call returns.
    with client.messages.stream(
        model=chosen_model,
        max_tokens=32000,
        system=chosen_framework.system_prompt,
        messages=[{"role": "user", "content": user_content}],
    ) as stream:
        response = stream.get_final_message()

    raw_text = strip_code_fence(extract_text(response))

    try:
        result = json.loads(raw_text)
    except json.JSONDecodeError as e:
        raise RuntimeError(
            f"Claude did not return valid JSON. Error: {e}\n\nRaw output:\n{raw_text[:2000]}"
        )

    if "test_cases" not in result or not isinstance(result["test_cases"], list):
        raise RuntimeError(
            f"Response missing 'test_cases' list. Got keys: {list(result.keys())}"
        )

    required_fields = ("tc_id", "layer", "name", "description", "steps",
                       "expected", "priority", "ac_ref", "comments")
    # v2 adds a tier; default it from the framework so every case carries one.
    for tc in result["test_cases"]:
        for field in required_fields:
            tc.setdefault(field, "")
        if not tc.get("tier"):
            tc["tier"] = chosen_framework.tier_of(tc.get("layer", "")) or ""

    return result, response.usage


def generate_test_cases(
    ac_text: str,
    image_paths: list[str] | None = None,
    model: str | None = None,
    framework: str | None = None,
) -> dict:
    """The suite alone. Unchanged contract - TestSuite forbids extra keys, so
    usage cannot simply be bolted onto the returned dict."""
    result, _usage = generate_test_cases_with_usage(ac_text, image_paths, model, framework)
    return result


def count_by_layer(result: dict) -> dict:
    counts: dict = {}
    for tc in result.get("test_cases", []):
        layer = tc.get("layer", "Unknown")
        counts[layer] = counts.get(layer, 0) + 1
    counts["total"] = sum(v for k, v in counts.items() if k != "total")
    return counts


# Smoke test:  python -m src.test_generator <ac_file> [image1 image2 ...]
if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()

    if len(sys.argv) < 2:
        print("Usage: python -m src.test_generator <ac_file> [image1 image2 ...]",
              file=sys.stderr)
        sys.exit(1)

    with open(sys.argv[1], "r", encoding="utf-8") as f:
        ac = f.read()

    image_paths = sys.argv[2:] if len(sys.argv) > 2 else None

    print(f"[Model: {os.environ.get('CLAUDE_MODEL', DEFAULT_MODEL)}]", file=sys.stderr)
    if image_paths:
        print(f"[Images: {len(image_paths)}]", file=sys.stderr)
        for p in image_paths:
            print(f"  - {p}", file=sys.stderr)
    else:
        print("[Images: none - text-only generation]", file=sys.stderr)
    print("[Generating test cases via Claude (this can take 30-90s)...]", file=sys.stderr)

    result = generate_test_cases(ac, image_paths=image_paths)
    counts = count_by_layer(result)

    print(f"\n[OK] Generated {counts['total']} test cases by layer:", file=sys.stderr)
    for layer, n in counts.items():
        if layer != "total":
            print(f"  {layer:14s} {n}", file=sys.stderr)

    print(json.dumps(result, indent=2, ensure_ascii=False))
