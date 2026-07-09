"""In-memory hybrid searcher — the offline retrieval smoke over seeded fixtures.

Composes the dense leg (FakeEmbedder cosine) and the lexical leg (TF-IDF) via
RRF, applies SearchFilters, and returns the top-k. This is the pure analog of
the DB-backed pgvector+FTS HybridSearcher wired at the §6 merge; the ranking
logic it exercises is exactly what ships behind the same protocol.
"""

from __future__ import annotations

import pytest

from common.retrieval_types import Chunk, HybridSearcher, SearchFilters
from retrieval.embedder import FakeEmbedder
from retrieval.search import InMemoryHybridSearcher


def _searcher(chunks: list[Chunk]) -> InMemoryHybridSearcher:
    # Wider dimension -> fewer hash collisions over the 17-doc corpus.
    return InMemoryHybridSearcher(chunks, FakeEmbedder(dimension=256))


def test_in_memory_searcher_satisfies_the_hybrid_searcher_protocol(
    chunks: list[Chunk],
) -> None:
    assert isinstance(_searcher(chunks), HybridSearcher)


def test_known_query_returns_expected_chunk_first_via_both_legs(
    chunks: list[Chunk],
) -> None:
    results = _searcher(chunks).search(
        "Azure cloud services revenue growth", SearchFilters(), k=5
    )
    top = results[0]
    assert top.chunk.chunk_id == "c0017"  # the MSFT 10-Q Azure/cloud chunk
    # Both legs surfaced it -> the result is genuinely hybrid, not one-legged.
    assert top.dense_rank is not None
    assert top.lexical_rank is not None


def test_ticker_filter_restricts_to_that_company(chunks: list[Chunk]) -> None:
    results = _searcher(chunks).search("revenue", SearchFilters(ticker="NVDA"), k=20)
    assert results
    assert {r.chunk.ticker for r in results} == {"NVDA"}


def test_form_type_filter_restricts_to_that_form(chunks: list[Chunk]) -> None:
    results = _searcher(chunks).search(
        "revenue net sales", SearchFilters(form_type="10-Q"), k=20
    )
    assert results
    assert {r.chunk.form_type for r in results} == {"10-Q"}


def test_fiscal_year_filter_restricts_to_that_year(chunks: list[Chunk]) -> None:
    results = _searcher(chunks).search(
        "revenue advertising", SearchFilters(fiscal_year=2022), k=20
    )
    assert results
    assert {r.chunk.fiscal_year for r in results} == {2022}


def test_section_key_filter_restricts_to_that_section(chunks: list[Chunk]) -> None:
    results = _searcher(chunks).search(
        "risk", SearchFilters(section_key="item_1a"), k=20
    )
    assert results
    assert {r.chunk.section_key for r in results} == {"item_1a"}


def test_combined_filters_intersect(chunks: list[Chunk]) -> None:
    results = _searcher(chunks).search(
        "services",
        SearchFilters(ticker="AAPL", section_key="item_7"),
        k=20,
    )
    assert results
    for r in results:
        assert r.chunk.ticker == "AAPL"
        assert r.chunk.section_key == "item_7"


def test_result_count_respects_k(chunks: list[Chunk]) -> None:
    results = _searcher(chunks).search("revenue", SearchFilters(), k=3)
    assert len(results) == 3


def test_filters_matching_nothing_return_empty(chunks: list[Chunk]) -> None:
    results = _searcher(chunks).search("revenue", SearchFilters(ticker="TSLA"), k=5)
    assert results == []


def test_results_are_sorted_by_score_descending(chunks: list[Chunk]) -> None:
    results = _searcher(chunks).search("cloud revenue services", SearchFilters(), k=10)
    scores = [r.score for r in results]
    assert scores == sorted(scores, reverse=True)


def test_nonpositive_k_raises(chunks: list[Chunk]) -> None:
    with pytest.raises(ValueError):
        _searcher(chunks).search("revenue", SearchFilters(), k=0)
