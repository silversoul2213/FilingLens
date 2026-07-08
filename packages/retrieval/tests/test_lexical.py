"""Deterministic lexical ranker (TF-IDF), the offline stand-in for Postgres FTS.

It ranks candidate chunks by query-term overlap, deterministically, with a
stable tie-break. Known-answer cases assert *orderings* that hold for any scorer
monotonic in term overlap (robust to the exact TF-IDF constants), plus an
explicit tie-break and a realistic fixture query.
"""

from __future__ import annotations

from retrieval.lexical import lexical_scores, rank_lexical

from common.retrieval_types import Chunk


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


def test_more_query_term_matches_rank_higher() -> None:
    d_two = _mk("c1", "revenue growth and revenue in services")  # revenue x2 + growth
    d_one = _mk("c2", "revenue increased this year")  # revenue x1
    d_none = _mk("c3", "gross margin percentage")  # no query terms
    ranked = rank_lexical("revenue growth", [d_one, d_two, d_none])
    assert [c.chunk_id for c in ranked] == ["c1", "c2"]  # d_none excluded


def test_ties_are_broken_by_chunk_id() -> None:
    # Identical bag of query terms -> identical score -> deterministic order.
    d_late = _mk("c2", "revenue growth")
    d_early = _mk("c1", "growth revenue")
    ranked = rank_lexical("revenue growth", [d_late, d_early])
    assert [c.chunk_id for c in ranked] == ["c1", "c2"]


def test_docs_without_query_terms_are_excluded() -> None:
    d_hit = _mk("c1", "cloud revenue")
    d_miss = _mk("c2", "employee headcount")
    ranked = rank_lexical("cloud", [d_hit, d_miss])
    assert [c.chunk_id for c in ranked] == ["c1"]


def test_empty_or_tokenless_query_returns_no_hits() -> None:
    docs = [_mk("c1", "revenue growth"), _mk("c2", "cloud services")]
    assert rank_lexical("", docs) == []
    assert rank_lexical("   ", docs) == []


def test_ranking_is_deterministic() -> None:
    docs = [_mk(f"c{i}", t) for i, t in enumerate(["a b", "b c", "c a b", "d"])]
    assert rank_lexical("a b c", docs) == rank_lexical("a b c", docs)


def test_scores_are_nonnegative_and_zero_only_for_nonmatches() -> None:
    d_hit = _mk("c1", "cloud revenue")
    d_miss = _mk("c2", "employee headcount")
    scores = lexical_scores("cloud revenue", [d_hit, d_miss])
    assert scores["c1"] > 0.0
    assert scores["c2"] == 0.0


def test_fixture_query_ranks_the_expected_chunk_first(chunks: list[Chunk]) -> None:
    # Only c0017 (MSFT 10-Q) mentions Azure; it also has cloud/services/revenue.
    ranked = rank_lexical("Azure cloud services revenue", chunks)
    assert ranked[0].chunk_id == "c0017"
    scores = lexical_scores("Azure cloud services revenue", chunks)
    assert scores["c0017"] > scores["c0006"]  # beats the MSFT 10-K cloud chunk
