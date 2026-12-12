"""Cross-encoder reranker behind the Reranker protocol.

The cross-encoder itself is the injected ``scorer`` (query, text) -> relevance;
the real system wraps ``sentence_transformers.CrossEncoder.predict``. Tests inject
a deterministic scorer so they stay offline and pin ordering, truncation, the
score/provenance update, and the tie-break — no model is loaded.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from common.retrieval_types import Chunk, Reranker, RetrievedChunk
from retrieval.reranker import CrossEncoderReranker


def _mk(chunk_id: str, text: str) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        filing_accession="0000000000-00-000000",
        ticker="X",
        cik="0",
        form_type="10-K",
        fiscal_year=2023,
        section_key="item_7",
        chunk_index=0,
        text=text,
        char_start=0,
        char_end=len(text),
        token_count=max(1, len(text.split())),
    )


def _rc(
    chunk_id: str,
    text: str,
    *,
    dense_rank: int | None = None,
    lexical_rank: int | None = None,
    score: float = 0.0,
) -> RetrievedChunk:
    return RetrievedChunk(
        chunk=_mk(chunk_id, text),
        score=score,
        dense_rank=dense_rank,
        lexical_rank=lexical_rank,
    )


def _lookup_scorer(scores: dict[str, float]) -> Callable[[str, str], float]:
    def _score(query: str, text: str) -> float:
        return scores[text]

    return _score


# Input order is by an earlier stage (dense); the reranker must override it.
INPUTS = [
    _rc("c1", "alpha", dense_rank=3, score=0.10),
    _rc("c2", "bravo", dense_rank=1, lexical_rank=2, score=0.50),
    _rc("c3", "charlie", dense_rank=2, lexical_rank=1, score=0.30),
]
SCORER = _lookup_scorer({"alpha": 0.9, "bravo": 0.2, "charlie": 0.7})


def test_reranker_satisfies_the_reranker_protocol() -> None:
    assert isinstance(CrossEncoderReranker(SCORER), Reranker)


def test_reranks_best_first_by_scorer_overriding_input_order() -> None:
    out = CrossEncoderReranker(SCORER).rerank("q", INPUTS, top_k=3)
    assert [rc.chunk.chunk_id for rc in out] == ["c1", "c3", "c2"]
    assert [rc.score for rc in out] == [0.9, 0.7, 0.2]


def test_truncates_to_top_k() -> None:
    out = CrossEncoderReranker(SCORER).rerank("q", INPUTS, top_k=2)
    assert [rc.chunk.chunk_id for rc in out] == ["c1", "c3"]


def test_score_is_updated_and_leg_ranks_are_preserved() -> None:
    out = CrossEncoderReranker(SCORER).rerank("q", INPUTS, top_k=3)
    top = out[0]  # c1 / "alpha"
    assert top.chunk.chunk_id == "c1"
    assert top.score == 0.9  # rerank score replaced the input score
    assert top.dense_rank == 3  # provenance carried through
    assert top.lexical_rank is None


def test_ties_are_broken_by_chunk_id() -> None:
    flat = _lookup_scorer({"alpha": 1.0, "bravo": 1.0, "charlie": 1.0})
    out = CrossEncoderReranker(flat).rerank("q", INPUTS, top_k=3)
    assert [rc.chunk.chunk_id for rc in out] == ["c1", "c2", "c3"]


def test_input_order_does_not_change_the_result() -> None:
    ranker = CrossEncoderReranker(SCORER)
    forward = ranker.rerank("q", INPUTS, top_k=3)
    backward = ranker.rerank("q", list(reversed(INPUTS)), top_k=3)
    assert [rc.chunk.chunk_id for rc in forward] == [
        rc.chunk.chunk_id for rc in backward
    ]


def test_empty_input_returns_empty() -> None:
    assert CrossEncoderReranker(SCORER).rerank("q", [], top_k=5) == []


def test_nonpositive_top_k_raises() -> None:
    with pytest.raises(ValueError):
        CrossEncoderReranker(SCORER).rerank("q", INPUTS, top_k=0)


def test_cross_encoder_predicts_the_candidate_list_in_one_call() -> None:
    from retrieval.reranker import cross_encoder_scorer

    calls: list[list[tuple[str, str]]] = []

    def predict(pairs: list[tuple[str, str]]) -> list[float]:
        calls.append(pairs)
        scores = {"alpha": 0.9, "bravo": 0.2, "charlie": 0.7}
        return [scores[text] for _, text in pairs]

    ranker = CrossEncoderReranker(
        cross_encoder_scorer(
            "fixture", max_length=512, predict=predict, count_tokens=lambda q, t: 5
        )
    )
    result = ranker.rerank("q", INPUTS, top_k=2)

    assert calls == [[("q", "alpha"), ("q", "bravo"), ("q", "charlie")]]
    assert [(row.chunk.chunk_id, row.score) for row in result] == [
        ("c1", 0.9),
        ("c3", 0.7),
    ]
