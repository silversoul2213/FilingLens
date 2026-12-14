"""DB-backed hybrid searcher (pgvector dense + Postgres FTS) — integration.

Seeds the fixture chunk corpus into the REAL migrated ``chunks`` table (behind a
rolled-back savepoint) and asserts the pgvector+FTS adapter satisfies the SAME
``HybridSearcher`` protocol and behavioral contract as the in-memory double. A
``FakeEmbedder(384)`` supplies the vectors, so the adapter is tested against the
real schema with NO model download — the model swap is a separate concern.

The parent filing/section are dummy FK targets: the searcher reads only the
(denormalized) ``chunks`` columns, so a single seed filing + section suffices.
"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy.orm import Session

from common.retrieval_types import (
    Chunk,
    HybridSearcher,
    RetrievedChunk,
    SearchFilters,
)
from ingestion.models import EMBEDDING_DIM, Filing, Section
from ingestion.models import Chunk as ChunkRow
from retrieval.db_search import DbHybridSearcher
from retrieval.embedder import FakeEmbedder
from retrieval.search import InMemoryHybridSearcher

pytestmark = pytest.mark.integration


def _seed(session: Session, chunks: list[Chunk]) -> None:
    embedder = FakeEmbedder(EMBEDDING_DIM)
    filing = Filing(
        cik="0000000000",
        ticker="ZZ",
        accession_number="0000000000-00-000000",
        form_type="10-K",
        fiscal_year=2000,
        fiscal_period="FY",
        filed_date=date(2000, 1, 1),
        period_end_date=date(2000, 1, 1),
        primary_doc_url="http://example.invalid",
    )
    session.add(filing)
    session.flush()
    section = Section(
        filing_id=filing.id,
        section_key="seed",
        title="seed",
        char_start=0,
        char_end=0,
        text="",
    )
    session.add(section)
    session.flush()
    vectors = embedder.embed_documents([c.text for c in chunks])
    session.add_all(
        [
            ChunkRow(
                chunk_id=c.chunk_id,
                filing_id=filing.id,
                section_id=section.id,
                filing_accession=c.filing_accession,
                ticker=c.ticker,
                cik=c.cik,
                form_type=c.form_type,
                fiscal_year=c.fiscal_year,
                section_key=c.section_key,
                chunk_index=c.chunk_index,
                text=c.text,
                char_start=c.char_start,
                char_end=c.char_end,
                token_count=c.token_count,
                embedding=vec,
            )
            for c, vec in zip(chunks, vectors, strict=True)
        ]
    )
    session.flush()


@pytest.fixture
def db_searcher(sync_db_session: Session, chunks: list[Chunk]) -> DbHybridSearcher:
    _seed(sync_db_session, chunks)
    # Same FakeEmbedder config used to seed, so embed_query is comparable to the
    # stored document vectors.
    return DbHybridSearcher(sync_db_session, FakeEmbedder(EMBEDDING_DIM))


def test_db_searcher_satisfies_the_hybrid_searcher_protocol(
    db_searcher: DbHybridSearcher,
) -> None:
    assert isinstance(db_searcher, HybridSearcher)


def test_db_searcher_matches_the_inmemory_contract(
    db_searcher: DbHybridSearcher, chunks: list[Chunk]
) -> None:
    # The adapter must honor the SAME behavioral contract as the in-memory double
    # — run the impl-agnostic checks against both.
    inmem = InMemoryHybridSearcher(chunks, FakeEmbedder(EMBEDDING_DIM))
    searchers: list[HybridSearcher] = [inmem, db_searcher]
    for searcher in searchers:
        res = searcher.search("revenue", SearchFilters(), k=3)
        assert len(res) <= 3
        assert all(isinstance(r, RetrievedChunk) for r in res)
        # A filter matching nothing yields [].
        assert searcher.search("revenue", SearchFilters(ticker="TSLA"), k=5) == []
        # Non-positive k raises before any query runs.
        with pytest.raises(ValueError):
            searcher.search("revenue", SearchFilters(), 0)


def test_known_query_returns_expected_chunk_first(
    db_searcher: DbHybridSearcher,
) -> None:
    results = db_searcher.search(
        "Azure cloud services revenue growth", SearchFilters(), k=5
    )
    assert results[0].chunk.chunk_id == "c0017"  # the MSFT 10-Q Azure/cloud chunk
    # Both legs surfaced it -> genuinely hybrid provenance, not one-legged.
    assert results[0].dense_rank is not None
    assert results[0].lexical_rank is not None


def test_ticker_filter_restricts_to_that_company(
    db_searcher: DbHybridSearcher,
) -> None:
    results = db_searcher.search("revenue", SearchFilters(ticker="NVDA"), k=20)
    assert results
    assert {r.chunk.ticker for r in results} == {"NVDA"}


def test_section_key_filter_restricts_to_that_section(
    db_searcher: DbHybridSearcher,
) -> None:
    results = db_searcher.search("risk", SearchFilters(section_key="item_1a"), k=20)
    assert results
    assert {r.chunk.section_key for r in results} == {"item_1a"}


def test_combined_filters_intersect(db_searcher: DbHybridSearcher) -> None:
    results = db_searcher.search(
        "services", SearchFilters(ticker="AAPL", section_key="item_7"), k=20
    )
    assert results
    for r in results:
        assert r.chunk.ticker == "AAPL"
        assert r.chunk.section_key == "item_7"


def test_result_count_respects_k(db_searcher: DbHybridSearcher) -> None:
    results = db_searcher.search("revenue", SearchFilters(), k=3)
    assert len(results) == 3


def test_dense_leg_orders_by_cosine_similarity(
    db_searcher: DbHybridSearcher, chunks: list[Chunk]
) -> None:
    # Guards the pgvector cosine ORDER BY specifically (the Azure known-answer
    # would float up on the lexical leg alone, so it does NOT exercise dense
    # ranking): the fused result carrying dense_rank==1 must be the chunk the
    # query is most cosine-similar to, computed independently here. FakeEmbedder
    # is deterministic and L2-normalizes, so cosine reduces to a dot product.
    def _cosine(a: list[float], b: list[float]) -> float:
        dot = sum(x * y for x, y in zip(a, b, strict=True))
        na = sum(x * x for x in a) ** 0.5
        nb = sum(x * x for x in b) ** 0.5
        return 0.0 if na == 0.0 or nb == 0.0 else dot / (na * nb)

    query = "Azure cloud services revenue growth"
    embedder = FakeEmbedder(EMBEDDING_DIM)
    query_vec = embedder.embed_query(query)
    doc_vecs = dict(
        zip(
            (c.chunk_id for c in chunks),
            embedder.embed_documents([c.text for c in chunks]),
            strict=True,
        )
    )
    expected_dense_top = max(
        chunks, key=lambda c: _cosine(query_vec, doc_vecs[c.chunk_id])
    ).chunk_id

    results = db_searcher.search(query, SearchFilters(), k=20)
    dense_top = next(r.chunk.chunk_id for r in results if r.dense_rank == 1)
    assert dense_top == expected_dense_top  # the pgvector cosine leg's #1


def test_nonpositive_k_raises(db_searcher: DbHybridSearcher) -> None:
    with pytest.raises(ValueError):
        db_searcher.search("revenue", SearchFilters(), 0)


def test_lexical_fallback_requires_a_filing_scope(
    db_searcher: DbHybridSearcher,
) -> None:
    query = "Azure unmatchedword"
    assert db_searcher.search_lexical(query, SearchFilters(ticker="MSFT")) == []

    scope = SearchFilters(
        ticker="MSFT", form_type="10-Q", fiscal_year=2023, section_key="item_2"
    )
    result = db_searcher.search_lexical(query, scope)
    assert {chunk.chunk_id for chunk in result} == {"c0017"}


def test_lexical_fallback_preserves_explicit_phrase(
    db_searcher: DbHybridSearcher,
) -> None:
    scope = SearchFilters(
        ticker="MSFT", form_type="10-Q", fiscal_year=2023, section_key="item_2"
    )

    assert db_searcher.search_lexical('"Azure unmatchedword"', scope) == []
