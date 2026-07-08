"""Cross-encoder reranker behind the ``Reranker`` protocol.

A cross-encoder scores each (query, chunk-text) pair jointly and is far more
accurate than the bi-encoder used for first-stage dense retrieval — but too
expensive to run over the whole corpus, so it reorders only the fused candidate
set. The model is injected as ``scorer`` (a ``(query, text) -> relevance``
callable); the real system passes one wrapping
``sentence_transformers.CrossEncoder.predict``. Keeping the model behind the
seam means this package imports no model and every unit test runs offline.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from common.retrieval_types import RetrievedChunk

# A cross-encoder relevance scorer: higher = more relevant.
Scorer = Callable[[str, str], float]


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
