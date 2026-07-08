"""In-memory hybrid searcher — the pure, offline analog of the DB-backed one.

Composes the two retrieval legs over an in-memory corpus: a dense leg (cosine
over an injected ``Embedder``) and a lexical leg (TF-IDF), fused with RRF, after
applying ``SearchFilters``. It implements the same ``HybridSearcher`` protocol as
the pgvector+FTS searcher wired at the §6 merge — so the ranking logic proven
here is exactly what ships; only the row source (memory vs. Postgres) differs.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from common.retrieval_types import (
    Chunk,
    Embedder,
    RetrievedChunk,
    SearchFilters,
)
from retrieval.fusion import reciprocal_rank_fusion
from retrieval.lexical import rank_lexical


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return 0.0 if na == 0.0 or nb == 0.0 else dot / (na * nb)


def _passes(chunk: Chunk, filters: SearchFilters) -> bool:
    return (
        (filters.ticker is None or chunk.ticker == filters.ticker)
        and (filters.form_type is None or chunk.form_type == filters.form_type)
        and (filters.fiscal_year is None or chunk.fiscal_year == filters.fiscal_year)
        and (filters.section_key is None or chunk.section_key == filters.section_key)
    )


class InMemoryHybridSearcher:
    """A ``HybridSearcher`` over an in-memory list of ``Chunk``s.

    Document vectors are embedded once at construction. Each ``search`` filters
    the corpus, ranks the survivors by dense cosine and by lexical TF-IDF, fuses
    the two rankings with RRF, and returns the best ``k``.
    """

    def __init__(
        self, chunks: Sequence[Chunk], embedder: Embedder, *, rrf_k: int = 60
    ) -> None:
        self._chunks = list(chunks)
        self._embedder = embedder
        self._rrf_k = rrf_k
        vectors = embedder.embed_documents([c.text for c in self._chunks])
        self._vectors: dict[str, list[float]] = {
            c.chunk_id: v for c, v in zip(self._chunks, vectors, strict=True)
        }

    def search(
        self, query: str, filters: SearchFilters, k: int
    ) -> list[RetrievedChunk]:
        if k <= 0:
            raise ValueError("k must be positive")
        candidates = [c for c in self._chunks if _passes(c, filters)]
        if not candidates:
            return []
        dense = self._dense_ranking(query, candidates)
        lexical = rank_lexical(query, candidates)
        fused = reciprocal_rank_fusion(dense, lexical, k=self._rrf_k)
        return fused[:k]

    def _dense_ranking(self, query: str, candidates: list[Chunk]) -> list[Chunk]:
        query_vec = self._embedder.embed_query(query)
        return sorted(
            candidates,
            key=lambda c: (-_cosine(query_vec, self._vectors[c.chunk_id]), c.chunk_id),
        )
