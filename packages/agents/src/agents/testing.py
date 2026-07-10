"""Deterministic AnswerModel fakes for offline tests and replay-mode evals.

Same convention as ``retrieval.embedder.FakeEmbedder``: protocol fakes are
shippable code, importable by any suite, never MagicMock chains.
"""

from __future__ import annotations

import re

from agents.synthesizer import ModelReply

_FIGURE_RE = re.compile(r"\$?\d{1,3}(?:,\d{3})+(?:\.\d+)?")
_BLOCK_RE = re.compile(r"^\[([^\[\]]+)\]\n(.*?)(?=\n\n\[|\n</context>)", re.M | re.S)


class ScriptedAnswerModel:
    """Returns a canned reply and records every (system, user) call."""

    def __init__(
        self,
        text: str,
        *,
        model: str = "claude-haiku-4-5",
        input_tokens: int = 7,
        output_tokens: int = 13,
        stop_reason: str | None = "end_turn",
        error: Exception | None = None,
    ) -> None:
        self._reply = ModelReply(
            text=text,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            stop_reason=stop_reason,
        )
        self._error = error
        self.calls: list[tuple[str, str]] = []

    async def generate(self, *, system: str, user: str) -> ModelReply:
        self.calls.append((system, user))
        if self._error is not None:
            raise self._error
        return self._reply


class GroundedExtractiveAnswerModel:
    """Answers ONLY from the prompt it is given — the non-circular e2e fake.

    Scans the rendered ``<context>`` blocks in rank order and echoes EVERY
    comma-grouped figure from the first figure-bearing block, citing that block;
    with no figure in evidence it emits the abstain sentinel. Real filing chunks
    hold whole financial tables, so echoing only the first figure would make
    the assertion target ("the answer contains 383,285") depend on table cell
    order; echoing all of them keeps the property honest — a figure can appear
    in the answer only if retrieval actually surfaced a chunk containing it.
    """

    def __init__(self, *, model: str = "claude-haiku-4-5") -> None:
        self._model = model
        self.calls: list[tuple[str, str]] = []

    async def generate(self, *, system: str, user: str) -> ModelReply:
        self.calls.append((system, user))
        text = "INSUFFICIENT_EVIDENCE"
        for tag, block_text in _BLOCK_RE.findall(user):
            figures = list(dict.fromkeys(_FIGURE_RE.findall(block_text)))
            if figures:
                text = f"The filing reports {', '.join(figures)}. [{tag}]"
                break
        return ModelReply(
            text=text,
            model=self._model,
            input_tokens=len(user.split()),
            output_tokens=len(text.split()),
            stop_reason="end_turn",
        )
