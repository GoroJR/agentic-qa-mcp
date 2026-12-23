"""Read the text out of a Messages API response, safely.

WHY THIS EXISTS

The original code did this:

    raw_text = response.content[0].text.strip()

That worked on claude-sonnet-4-5, where thinking was off unless you asked for
it, so the first content block was the text block. On the current models
thinking is ON by default and cannot be turned off, so content[0] is a
`thinking` block and `.text` raises AttributeError - or, worse, returns an
empty string, and the JSON parse fails with a confusing message instead.

A response's content is a LIST of blocks of different types. Never index it
positionally; find the block you want by type.

This also checks `stop_reason` before reading anything, because the three ways
a response can be useless all look like "bad JSON" otherwise:

  max_tokens                - the JSON is real but cut off mid-object
  refusal                   - a safety classifier declined; content is not yours
  schema_enforcement_failed - output never matched the schema; discard it
"""

from __future__ import annotations


class ResponseError(RuntimeError):
    """The response cannot be used, and the message says why."""


def extract_text(response) -> str:
    """Return the concatenated text blocks of a Messages API response.

    Raises ResponseError with an actionable message when the response stopped
    for a reason that makes its content unusable.
    """
    stop_reason = getattr(response, "stop_reason", None)

    if stop_reason == "max_tokens":
        raise ResponseError(
            "The model hit max_tokens, so its output is cut off mid-structure. "
            "Raise max_tokens, or ask for fewer test cases in one call."
        )

    if stop_reason == "refusal":
        details = getattr(response, "stop_details", None)
        category = getattr(details, "category", None) or "unspecified"
        raise ResponseError(
            f"The model declined this request (category: {category}). "
            "Nothing was generated. Check the ticket text for anything that "
            "could read as a request for harmful content."
        )

    if stop_reason == "schema_enforcement_failed":
        raise ResponseError(
            "The model's output never matched the required schema. "
            "Discard this response and retry; a retry often succeeds."
        )

    blocks = getattr(response, "content", None)
    if not blocks:
        raise ResponseError(f"The response has no content blocks (stop_reason: {stop_reason}).")

    # Find text by TYPE, never by position: thinking blocks come first on
    # current models, and there can be several blocks of either kind.
    parts = [
        block.text
        for block in blocks
        if getattr(block, "type", None) == "text" and getattr(block, "text", None)
    ]

    if not parts:
        kinds = ", ".join(sorted({getattr(b, "type", "?") for b in blocks})) or "none"
        raise ResponseError(
            f"The response carried no text block (block types present: {kinds}; "
            f"stop_reason: {stop_reason}). On current models the first block is "
            "usually a thinking block, so reading content[0].text is a bug."
        )

    return "".join(parts).strip()


def strip_code_fence(text: str) -> str:
    """Remove a leading ``` fence and its closing ``` , if present.

    Models often wrap JSON in a fence despite being told not to. The original
    inline version assumed the fence was the first AND last line; this one
    only strips what is actually there.
    """
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped

    lines = stripped.split("\n")
    lines = lines[1:]  # drop the opening fence (and any language tag)
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and lines[-1].strip() == "```":
        lines.pop()
    return "\n".join(lines).strip()
