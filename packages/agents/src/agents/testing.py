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

    Emits one cited sentence per figure-bearing ``<context>`` block, echoing
    every comma-grouped figure in that block; with no figure anywhere it emits
    the abstain sentinel. An assertion like "the answer contains 383,285 and a
    citation whose quote carries it" is therefore exactly the retrieval
    property lifted through /ask: it holds iff retrieval put a chunk containing
    that figure into the context. Echoing all blocks/figures (not just the
    first) keeps the property independent of rank order and table cell order.
    """

    def __init__(self, *, model: str = "claude-haiku-4-5") -> None:
        self._model = model
        self.calls: list[tuple[str, str]] = []

    async def generate(self, *, system: str, user: str) -> ModelReply:
        self.calls.append((system, user))
        sentences = []
        for tag, block_text in _BLOCK_RE.findall(user):
            figures = list(dict.fromkeys(_FIGURE_RE.findall(block_text)))
            if figures:
                sentences.append(f"The filing reports {', '.join(figures)}. [{tag}]")
        text = " ".join(sentences) if sentences else "INSUFFICIENT_EVIDENCE"
        return ModelReply(
            text=text,
            model=self._model,
            input_tokens=len(user.split()),
            output_tokens=len(text.split()),
            stop_reason="end_turn",
        )
