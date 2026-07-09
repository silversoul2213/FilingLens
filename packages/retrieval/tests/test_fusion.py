"""Reciprocal Rank Fusion of the dense and lexical legs.

Fused score is Sum over legs of 1/(k + rank) (rank 1-based). Known-answer tests
use a small k so the arithmetic is checkable by hand; a separate test pins the
default k=60. Fusion also records each leg's 1-based rank (or None) on the
RetrievedChunk for debugging/ablation, and breaks score ties deterministically.
"""

from __future__ import annotations

import pytest

from common.retrieval_types import Chunk, RetrievedChunk
from retrieval.fusion import reciprocal_rank_fusion


def _mk(chunk_id: str) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        filing_accession="0000000000-00-000000",
        ticker="X",
        cik="0",
        form_type="10-K",
        fiscal_year=2023,
        section_key="item_7",
        chunk_index=0,
        text="x",
        char_start=0,
        char_end=1,
        token_count=1,
    )


CHUNKS = {cid: _mk(cid) for cid in ("A", "B", "C", "D")}


def _by_id(fused: list[RetrievedChunk]) -> dict[str, RetrievedChunk]:
    return {rc.chunk.chunk_id: rc for rc in fused}


def test_known_fusion_order_and_scores() -> None:
    # dense ranks: A=1, B=2, C=3 ; lexical ranks: B=1, D=2, A=3 ; k=1.
    dense = [CHUNKS["A"], CHUNKS["B"], CHUNKS["C"]]
    lexical = [CHUNKS["B"], CHUNKS["D"], CHUNKS["A"]]
    fused = reciprocal_rank_fusion(dense, lexical, k=1)

    # A = 1/2 + 1/4 = 0.75 ; B = 1/3 + 1/2 = 0.8333 ; C = 1/4 ; D = 1/3.
    assert [rc.chunk.chunk_id for rc in fused] == ["B", "A", "D", "C"]
    rc = _by_id(fused)
    assert rc["B"].score == pytest.approx(1 / 3 + 1 / 2)
    assert rc["A"].score == pytest.approx(1 / 2 + 1 / 4)
    assert rc["D"].score == pytest.approx(1 / 3)
    assert rc["C"].score == pytest.approx(1 / 4)


def test_per_leg_ranks_are_recorded_one_based_or_none() -> None:
    dense = [CHUNKS["A"], CHUNKS["B"], CHUNKS["C"]]
    lexical = [CHUNKS["B"], CHUNKS["D"], CHUNKS["A"]]
    rc = _by_id(reciprocal_rank_fusion(dense, lexical, k=1))

    assert (rc["A"].dense_rank, rc["A"].lexical_rank) == (1, 3)
    assert (rc["B"].dense_rank, rc["B"].lexical_rank) == (2, 1)
    assert (rc["C"].dense_rank, rc["C"].lexical_rank) == (3, None)  # dense only
    assert (rc["D"].dense_rank, rc["D"].lexical_rank) == (None, 2)  # lexical only


def test_score_ties_are_broken_by_chunk_id() -> None:
    # dense [A,B], lexical [B,A], k=1 -> A and B both score 1/2 + 1/3.
    fused = reciprocal_rank_fusion(
        [CHUNKS["A"], CHUNKS["B"]], [CHUNKS["B"], CHUNKS["A"]], k=1
    )
    assert fused[0].score == pytest.approx(fused[1].score)
    assert [rc.chunk.chunk_id for rc in fused] == ["A", "B"]  # ascending chunk_id


def test_default_k_is_60() -> None:
    fused = reciprocal_rank_fusion([CHUNKS["A"]], [])
    assert fused[0].score == pytest.approx(1 / 61)


def test_every_input_chunk_appears_exactly_once() -> None:
    dense = [CHUNKS["A"], CHUNKS["B"], CHUNKS["C"]]
    lexical = [CHUNKS["B"], CHUNKS["D"], CHUNKS["A"]]
    ids = [rc.chunk.chunk_id for rc in reciprocal_rank_fusion(dense, lexical)]
    assert sorted(ids) == ["A", "B", "C", "D"]


def test_output_is_sorted_by_score_descending() -> None:
    dense = [CHUNKS["A"], CHUNKS["B"], CHUNKS["C"]]
    lexical = [CHUNKS["D"], CHUNKS["C"], CHUNKS["B"]]
    scores = [rc.score for rc in reciprocal_rank_fusion(dense, lexical)]
    assert scores == sorted(scores, reverse=True)


def test_empty_inputs_fuse_to_empty() -> None:
    assert reciprocal_rank_fusion([], []) == []


def test_nonpositive_k_raises() -> None:
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([CHUNKS["A"]], [], k=0)
