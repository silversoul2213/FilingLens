"""Cross-encoder reranker behind the ``Reranker`` protocol.

A cross-encoder scores each (query, chunk-text) pair jointly and is far more
accurate than the bi-encoder used for first-stage dense retrieval — but too
expensive to run over the whole corpus, so it reorders only the fused candidate
set. The model is injected as ``scorer`` (a ``(query, text) -> relevance``
callable); ``cross_encoder_scorer`` builds the real one wrapping
``sentence_transformers.CrossEncoder.predict``. Keeping the model behind the seam
means ``CrossEncoderReranker`` imports no model and every unit test runs offline.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import structlog

from common.retrieval_types import RetrievedChunk

_log = structlog.get_logger(__name__)

# A cross-encoder relevance scorer: higher = more relevant.
Scorer = Callable[[str, str], float]

# Seams the real model provides, injectable as fakes in tests.
Predict = Callable[[list[tuple[str, str]]], list[float]]
CountTokens = Callable[[str, str], int]


class CrossEncoderReranker:
    """Reorders candidate ``RetrievedChunk``s by an injected cross-encoder scorer."""

    def __init__(self, scorer: Scorer) -> None:
        self._scorer = scorer

    def rerank(
        self, query: str, chunks: Sequence[RetrievedChunk], top_k: int
    ) -> list[RetrievedChunk]:
        """Return the best ``top_k`` candidates, best-first.

        Each candidate's ``score`` is replaced by its cross-encoder relevance;
        the per-leg ranks (``dense_rank`` / ``lexical_rank``) are carried through
        as provenance. Score ties break by ``chunk_id`` for determinism.
        """
        if top_k <= 0:
            raise ValueError("top_k must be positive")
        rescored = [
            RetrievedChunk(
                chunk=rc.chunk,
                score=self._scorer(query, rc.chunk.text),
                dense_rank=rc.dense_rank,
                lexical_rank=rc.lexical_rank,
            )
            for rc in chunks
        ]
        rescored.sort(key=lambda rc: (-rc.score, rc.chunk.chunk_id))
        return rescored[:top_k]


def cross_encoder_scorer(
    model_name: str,
    *,
    max_length: int,
    predict: Predict | None = None,
    count_tokens: CountTokens | None = None,
) -> Scorer:
    """A ``Scorer`` wrapping a cross-encoder's (query, chunk) relevance.

    The model + tokenizer are lazy-loaded (``sentence_transformers``) unless
    ``predict`` / ``count_tokens`` are injected (tests). The cross-encoder
    truncates a pair past ``max_length`` tokens; because a chunk can exceed it
    (the chunker budgets whitespace tokens, not bge subwords) and the answer may
    sit in the tail, an over-length pair is logged rather than dropped silently.
    """
    if predict is None or count_tokens is None:
        predict, count_tokens = _load_cross_encoder(model_name, max_length)

    def score(query: str, text: str) -> float:
        n_tokens = count_tokens(query, text)
        if n_tokens > max_length:
            _log.warning(
                "cross_encoder_input_truncated",
                tokens=n_tokens,
                max_length=max_length,
            )
        return predict([(query, text)])[0]

    return score


def _load_cross_encoder(
    model_name: str, max_length: int
) -> tuple[Predict, CountTokens]:
    """Load the real CrossEncoder + tokenizer (live glue — never on the test path)."""
    from sentence_transformers import CrossEncoder

    model = CrossEncoder(model_name, max_length=max_length)

    def predict(pairs: list[tuple[str, str]]) -> list[float]:
        return [float(s) for s in model.predict(pairs)]

    def count_tokens(query: str, text: str) -> int:
        return len(model.tokenizer(query, text)["input_ids"])

    return predict, count_tokens
