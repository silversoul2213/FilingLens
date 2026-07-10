"""AnthropicAnswerModel: replayed /v1/messages cassettes via respx — no live calls.

respx intercepts the SDK's httpx transport (`assert_all_mocked` is respx's
default, so any un-mocked egress fails the test). The client is built with
``max_retries=0`` so error-mapping tests don't sleep through SDK backoff.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from agents.synthesizer import (
    AnswerModelConfigError,
    AnswerModelUpstreamError,
    AnthropicAnswerModel,
)
from anthropic import AsyncAnthropic

_FIXTURES = Path(__file__).parent / "fixtures"
_MESSAGES_URL = "https://api.anthropic.com/v1/messages"


def _cassette() -> dict[str, Any]:
    raw = (_FIXTURES / "anthropic_messages_response.json").read_text()
    return json.loads(raw)  # type: ignore[no-any-return]


def _adapter() -> AnthropicAnswerModel:
    client = AsyncAnthropic(api_key="test-key", max_retries=0)
    return AnthropicAnswerModel(client, model="claude-haiku-4-5", max_tokens=512)


async def test_adapter_returns_text_and_token_counts_from_the_cassette() -> None:
    body = _cassette()
    with respx.mock:
        respx.post(_MESSAGES_URL).mock(return_value=httpx.Response(200, json=body))

        reply = await _adapter().generate(system="rules", user="question")

    assert reply.text == body["content"][0]["text"]
    assert reply.model == "claude-haiku-4-5"
    # Hand-authored cassette values — independent of any implementation output.
    assert reply.input_tokens == 412
    assert reply.output_tokens == 31
    assert reply.stop_reason == "end_turn"


async def test_adapter_sends_haiku_model_system_prompt_and_user_message() -> None:
    with respx.mock:
        route = respx.post(_MESSAGES_URL).mock(
            return_value=httpx.Response(200, json=_cassette())
        )

        await _adapter().generate(
            system="SYSTEM RULES",
            user="<context>\n[tag]\ntext\n</context>\n\nQuestion: q?",
        )

    assert route.called
    sent = json.loads(route.calls.last.request.content)
    assert sent["model"] == "claude-haiku-4-5"
    assert sent["max_tokens"] == 512
    assert sent["temperature"] == 0.0
    assert sent["system"] == "SYSTEM RULES"
    assert sent["messages"] == [
        {
            "role": "user",
            "content": "<context>\n[tag]\ntext\n</context>\n\nQuestion: q?",
        }
    ]


async def test_adapter_maps_authentication_error_to_config_error() -> None:
    error_body = {
        "type": "error",
        "error": {"type": "authentication_error", "message": "invalid x-api-key"},
    }
    with respx.mock:
        respx.post(_MESSAGES_URL).mock(
            return_value=httpx.Response(401, json=error_body)
        )

        with pytest.raises(AnswerModelConfigError):
            await _adapter().generate(system="s", user="u")


async def test_adapter_maps_overloaded_to_upstream_error() -> None:
    error_body = {
        "type": "error",
        "error": {"type": "overloaded_error", "message": "Overloaded"},
    }
    with respx.mock:
        respx.post(_MESSAGES_URL).mock(
            return_value=httpx.Response(529, json=error_body)
        )

        with pytest.raises(AnswerModelUpstreamError):
            await _adapter().generate(system="s", user="u")


async def test_adapter_maps_connection_error_to_upstream_error() -> None:
    with respx.mock:
        respx.post(_MESSAGES_URL).mock(side_effect=httpx.ConnectError("boom"))

        with pytest.raises(AnswerModelUpstreamError):
            await _adapter().generate(system="s", user="u")
