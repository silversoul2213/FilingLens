"""The AnswerModel seam and its Anthropic adapter.

The synthesizer narrates over retrieved context; it never does arithmetic (all
computed numbers come from the deterministic table engine with provenance).
Errors are translated to agents-level types so callers never import the SDK:
config errors are ours to fix (bad key, unknown model); upstream errors are
transient and arrive only after the SDK's own retries.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import anthropic


class AnswerModelError(Exception):
    """Base class for answer-model failures."""


class AnswerModelConfigError(AnswerModelError):
    """Our configuration or request is wrong — retrying cannot help."""


class AnswerModelUpstreamError(AnswerModelError):
    """Transient upstream failure (429/5xx/529/network) after SDK retries."""


@dataclass(frozen=True, slots=True)
class ModelReply:
    """One completion: raw text plus the usage the cost meter will need."""

    text: str
    model: str
    input_tokens: int
    output_tokens: int
    stop_reason: str | None


@runtime_checkable
class AnswerModel(Protocol):
    """Seam for the answer-writing model; faked in every unit test."""

    async def generate(self, *, system: str, user: str) -> ModelReply: ...


class AnthropicAnswerModel:
    """AnswerModel over the Anthropic Messages API (Haiku on the fast path)."""

    def __init__(
        self, client: anthropic.AsyncAnthropic, *, model: str, max_tokens: int
    ) -> None:
        self._client = client
        self._model = model
        self._max_tokens = max_tokens

    async def generate(self, *, system: str, user: str) -> ModelReply:
        try:
            message = await self._client.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                # Deterministic replies so recorded cassettes stay meaningful
                # (.claude/rules/testing.md). Valid on Haiku 4.5.
                temperature=0.0,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
        except (
            anthropic.AuthenticationError,
            anthropic.PermissionDeniedError,
            anthropic.NotFoundError,
            anthropic.BadRequestError,
        ) as exc:
            raise AnswerModelConfigError(str(exc)) from exc
        except anthropic.APIError as exc:
            # Rate limits, 5xx, 529 overloaded, connect/timeout — all transient.
            raise AnswerModelUpstreamError(str(exc)) from exc

        text = "".join(block.text for block in message.content if block.type == "text")
        return ModelReply(
            text=text,
            model=message.model,
            input_tokens=message.usage.input_tokens,
            output_tokens=message.usage.output_tokens,
            stop_reason=message.stop_reason,
        )
