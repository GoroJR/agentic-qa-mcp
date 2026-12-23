"""Tests for reading text out of a Messages API response.

These guard a real regression: the code read response.content[0].text, which
worked while thinking was off by default and broke silently when the model was
bumped to one where thinking is always on and the first block is a thinking
block.
"""

import pytest

from src.response_text import ResponseError, extract_text, strip_code_fence


class Block:
    def __init__(self, type, text=None, thinking=None):
        self.type = type
        if text is not None:
            self.text = text
        if thinking is not None:
            self.thinking = thinking


class Response:
    def __init__(self, content, stop_reason="end_turn", stop_details=None):
        self.content = content
        self.stop_reason = stop_reason
        self.stop_details = stop_details


class StopDetails:
    def __init__(self, category):
        self.category = category


# ---------------------------------------------------------------- the regression

def test_thinking_block_first_is_skipped():
    """The exact shape that broke: thinking block at index 0."""
    response = Response([
        Block("thinking", thinking="Let me work through the AC..."),
        Block("text", text='{"test_cases": []}'),
    ])
    assert extract_text(response) == '{"test_cases": []}'


def test_text_only_response_still_works():
    """The old shape must keep working - older models, and thinking-off paths."""
    assert extract_text(Response([Block("text", text="hello")])) == "hello"


def test_several_text_blocks_are_joined_in_order():
    response = Response([
        Block("thinking", thinking="..."),
        Block("text", text='{"a":'),
        Block("text", text=' 1}'),
    ])
    assert extract_text(response) == '{"a": 1}'


def test_thinking_only_response_names_the_bug():
    response = Response([Block("thinking", thinking="...")])
    with pytest.raises(ResponseError) as exc:
        extract_text(response)
    assert "thinking" in str(exc.value)
    assert "content[0].text" in str(exc.value)


# ---------------------------------------------------------------- stop reasons

def test_max_tokens_is_reported_as_truncation_not_bad_json():
    response = Response([Block("text", text='{"test_cases": [{"tc_id"')],
                        stop_reason="max_tokens")
    with pytest.raises(ResponseError) as exc:
        extract_text(response)
    assert "max_tokens" in str(exc.value)


def test_refusal_names_the_category():
    response = Response([], stop_reason="refusal", stop_details=StopDetails("cyber"))
    with pytest.raises(ResponseError) as exc:
        extract_text(response)
    assert "cyber" in str(exc.value)


def test_refusal_without_details_still_raises_cleanly():
    with pytest.raises(ResponseError) as exc:
        extract_text(Response([], stop_reason="refusal"))
    assert "unspecified" in str(exc.value)


def test_schema_enforcement_failure_says_to_retry():
    with pytest.raises(ResponseError) as exc:
        extract_text(Response([Block("text", text="{}")],
                              stop_reason="schema_enforcement_failed"))
    assert "retry" in str(exc.value).lower()


def test_empty_content_raises():
    with pytest.raises(ResponseError):
        extract_text(Response([]))


# ---------------------------------------------------------------- fences

def test_plain_json_is_untouched():
    assert strip_code_fence('{"a": 1}') == '{"a": 1}'


def test_fence_with_language_tag_is_stripped():
    assert strip_code_fence('```json\n{"a": 1}\n```') == '{"a": 1}'


def test_bare_fence_is_stripped():
    assert strip_code_fence('```\n{"a": 1}\n```') == '{"a": 1}'


def test_trailing_whitespace_after_fence_is_handled():
    assert strip_code_fence('```json\n{"a": 1}\n```\n\n') == '{"a": 1}'


def test_unclosed_fence_does_not_eat_the_last_line():
    """The old lines[1:-1] trick silently dropped a real line of JSON here."""
    assert strip_code_fence('```json\n{"a": 1}') == '{"a": 1}'
