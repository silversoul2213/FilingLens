"""Locks the Day-1 shared retrieval-type contract (``docs/CONTRACT_DAY1.md`` §2).

These types are the seam two parallel tracks build against — ingestion produces
``Chunk`` rows, retrieval consumes them through the protocols — and the file is
FROZEN for Day 1. This test pins the exact field names and order of each
dataclass, their immutability (``frozen``), and that the protocols are
``runtime_checkable``, so an accidental rename/reorder that would silently break
the retrieval track fails here first.

Expected field lists are written out by hand from the contract doc, not derived
from the module under test (anti-gaming rule).
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError, fields

import pytest
from common.retrieval_types import (
    Chunk,
    Embedder,
    HybridSearcher,
    Reranker,
    RetrievedChunk,
    SearchFilters,
)

# One fixture chunk in Track B's exact wire shape (CONTRACT_DAY1.md §5). If the
# dataclass drifts from this, Track B's committed fixtures stop loading.
FIXTURE_CHUNK = {
    "chunk_id": "c0001",
    "filing_accession": "0000320193-23-000106",
    "ticker": "AAPL",
    "cik": "0000320193",
    "form_type": "10-K",
    "fiscal_year": 2023,
    "section_key": "item_7",
    "chunk_index": 0,
    "text": "Net sales increased ...",
    "char_start": 0,
    "char_end": 512,
    "token_count": 118,
}


def test_chunk_field_names_and_order_are_frozen() -> None:
    assert [f.name for f in fields(Chunk)] == [
        "chunk_id",
        "filing_accession",
        "ticker",
        "cik",
        "form_type",
        "fiscal_year",
        "section_key",
        "chunk_index",
        "text",
        "char_start",
        "char_end",
        "token_count",
    ]


def test_retrieved_chunk_field_names_and_defaults() -> None:
    assert [f.name for f in fields(RetrievedChunk)] == [
        "chunk",
        "score",
        "dense_rank",
        "lexical_rank",
    ]

    rc = RetrievedChunk(chunk=Chunk(**FIXTURE_CHUNK), score=1.5)

    # Per-signal ranks are optional; absence means "not surfaced by that leg".
    assert rc.dense_rank is None
    assert rc.lexical_rank is None


def test_search_filters_default_to_no_filter() -> None:
    assert [f.name for f in fields(SearchFilters)] == [
        "ticker",
        "form_type",
        "fiscal_year",
        "section_key",
    ]
    # All-None means "search everything".
    empty = SearchFilters()
    assert (
        empty.ticker,
        empty.form_type,
        empty.fiscal_year,
        empty.section_key,
    ) == (None, None, None, None)


def test_chunk_accepts_track_b_fixture_shape() -> None:
    # The §5 fixture wire shape must construct a valid Chunk unchanged.
    chunk = Chunk(**FIXTURE_CHUNK)

    assert chunk.filing_accession == "0000320193-23-000106"
    assert chunk.cik == "0000320193"  # 10-digit zero-padded, kept as str
    assert chunk.fiscal_year == 2023


def test_chunk_is_immutable() -> None:
    chunk = Chunk(**FIXTURE_CHUNK)

    # frozen=True: a chunk is a value, never mutated after ingestion.
    with pytest.raises(FrozenInstanceError):
        chunk.text = "tampered"  # type: ignore[misc]


class _FakeEmbedder:
    """Minimal structural implementation of the Embedder protocol."""

    dimension = 3

    def embed_documents(self, texts: object) -> list[list[float]]:
        return [[0.0, 0.0, 0.0]]

    def embed_query(self, text: object) -> list[float]:
        return [0.0, 0.0, 0.0]


class _FakeReranker:
    def rerank(
        self, query: object, chunks: object, top_k: object
    ) -> list[RetrievedChunk]:
        return []


class _FakeSearcher:
    def search(self, query: object, filters: object, k: object) -> list[RetrievedChunk]:
        return []


def test_protocols_are_runtime_checkable_structurally() -> None:
    # Any object with the right shape satisfies the protocol — the whole point of
    # the seam is that FakeEmbedder/fixtures slot in without inheritance.
    assert isinstance(_FakeEmbedder(), Embedder)
    assert isinstance(_FakeReranker(), Reranker)
    assert isinstance(_FakeSearcher(), HybridSearcher)


def test_protocol_rejects_missing_members() -> None:
    assert not isinstance(object(), Embedder)
    assert not isinstance(_FakeReranker(), Embedder)  # no embed_* / dimension
