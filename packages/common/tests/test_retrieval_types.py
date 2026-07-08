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

import json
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

# The verbatim fixture wire line from CONTRACT_DAY1.md §5 (one JSONL row). Kept
# byte-for-byte so a doc/code drift in the wire shape is caught here. NOTE: §5
# writes the CIK non-padded ("320193"); PROJECT_FACTS uses 10-digit zero-padded
# ("0000320193"). The field is `str` either way, so this test asserts the value
# round-trips rather than pinning a padding — the padding convention is flagged
# for the humans to settle, not frozen by this test.
FIXTURE_CHUNK_LINE = (
    '{"chunk_id":"c0001","filing_accession":"0000320193-23-000106",'
    '"ticker":"AAPL","cik":"320193","form_type":"10-K","fiscal_year":2023,'
    '"section_key":"item_7","chunk_index":0,"text":"Net sales increased ...",'
    '"char_start":0,"char_end":512,"token_count":118}'
)

# A typed sample for the structural tests (explicit kwargs so mypy checks it).
SAMPLE_CHUNK = Chunk(
    chunk_id="c0001",
    filing_accession="0000320193-23-000106",
    ticker="AAPL",
    cik="0000320193",
    form_type="10-K",
    fiscal_year=2023,
    section_key="item_7",
    chunk_index=0,
    text="Net sales increased ...",
    char_start=0,
    char_end=512,
    token_count=118,
)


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

    rc = RetrievedChunk(chunk=SAMPLE_CHUNK, score=1.5)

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

    empty = SearchFilters()

    # All-None means "search everything".
    assert (
        empty.ticker,
        empty.form_type,
        empty.fiscal_year,
        empty.section_key,
    ) == (None, None, None, None)


def test_chunk_accepts_fixture_wire_shape_from_contract_section_5() -> None:
    data = json.loads(FIXTURE_CHUNK_LINE)

    chunk = Chunk(**data)

    # The §5 field set constructs a Chunk unchanged; values round-trip (the CIK
    # carries through as the raw string, padding not asserted — see note above).
    assert chunk.chunk_id == "c0001"
    assert chunk.filing_accession == "0000320193-23-000106"
    assert chunk.cik == data["cik"]
    assert chunk.fiscal_year == 2023
    assert chunk.token_count == 118


def test_chunk_is_immutable() -> None:
    # frozen=True: a chunk is a value, never mutated after ingestion. Assign via
    # setattr through a variable name so the *runtime* guard is exercised — a
    # literal ``chunk.text = ...`` is caught statically by mypy (read-only)
    # instead of reaching the runtime FrozenInstanceError this asserts.
    field_name = "text"
    with pytest.raises(FrozenInstanceError):
        setattr(SAMPLE_CHUNK, field_name, "tampered")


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
