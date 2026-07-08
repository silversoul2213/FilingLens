"""Reciprocal Rank Fusion (RRF) of the dense and lexical retrieval legs.

RRF combines two rankings without needing calibrated scores: a chunk's fused
score is ``sum(1 / (k + rank))`` over the legs that ranked it (rank 1-based).
``k`` (default 60, the canonical value) damps the contribution of top ranks so a
single leg cannot dominate. Each leg's 1-based rank is recorded on the
``RetrievedChunk`` (``None`` if that leg did not surface the chunk) for debugging
and an eventual dense-vs-hybrid ablation. Score ties break by ``chunk_id``.
"""

from __future__ import annotations

from collections.abc import Sequence

from common.retrieval_types import Chunk, RetrievedChunk


def _rank_map(ranking: Sequence[Chunk]) -> dict[str, int]:
    """chunk_id -> 1-based rank; first occurrence wins if a leg repeats a chunk."""
    ranks: dict[str, int] = {}
    for i, chunk in enumerate(ranking):
        ranks.setdefault(chunk.chunk_id, i + 1)
    return ranks


def reciprocal_rank_fusion(
    dense: Sequence[Chunk],
    lexical: Sequence[Chunk],
    *,
    k: int = 60,
) -> list[RetrievedChunk]:
    """Fuse a ``dense`` and a ``lexical`` ranking into one, best-first."""
    if k <= 0:
        raise ValueError("k must be positive")

    dense_rank = _rank_map(dense)
    lexical_rank = _rank_map(lexical)

    # Union of ranked chunks, keyed by id, keeping one concrete Chunk object.
    chunks: dict[str, Chunk] = {}
    for chunk in (*dense, *lexical):
        chunks.setdefault(chunk.chunk_id, chunk)

    fused: list[RetrievedChunk] = []
    for cid, chunk in chunks.items():
        dr = dense_rank.get(cid)
        lr = lexical_rank.get(cid)
        score = 0.0
        if dr is not None:
            score += 1.0 / (k + dr)
        if lr is not None:
            score += 1.0 / (k + lr)
        fused.append(
            RetrievedChunk(chunk=chunk, score=score, dense_rank=dr, lexical_rank=lr)
        )

    fused.sort(key=lambda rc: (-rc.score, rc.chunk.chunk_id))
    return fused
