"""Shared fixtures for the agents test suite.

Chunk factories only — every test here is offline and pure. The real corpus,
DB, and models never appear in this package's tests (see .claude/rules/testing.md).
Factories are exposed as fixtures (not module imports) because the suite runs
under ``--import-mode=importlib`` with no test packages.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from common.retrieval_types import Chunk, RetrievedChunk

ChunkFactory = Callable[..., Chunk]
RetrievedFactory = Callable[..., RetrievedChunk]


def _make_chunk(
    *,
    accession: str = "0000320193-23-000106",
    ticker: str = "AAPL",
    cik: str = "0000320193",
    form_type: str = "10-K",
    fiscal_year: int = 2023,
    section_key: str = "item_7",
    chunk_index: int = 0,
    text: str = "Net sales were $383,285 million in fiscal 2023.",
) -> Chunk:
    """A valid Chunk with overridable fields; chunk_id follows the chunker's shape."""
    return Chunk(
        chunk_id=f"{accession}:{section_key}:{chunk_index}",
        filing_accession=accession,
        ticker=ticker,
        cik=cik,
        form_type=form_type,
        fiscal_year=fiscal_year,
        section_key=section_key,
        chunk_index=chunk_index,
        text=text,
        char_start=0,
        char_end=len(text),
        token_count=len(text.split()),
    )


def _retrieved(chunk: Chunk, *, score: float = 1.0) -> RetrievedChunk:
    return RetrievedChunk(chunk=chunk, score=score)


@pytest.fixture
def make_chunk() -> ChunkFactory:
    return _make_chunk


@pytest.fixture
def retrieved() -> RetrievedFactory:
    return _retrieved


@pytest.fixture
def reranked_chunks() -> list[RetrievedChunk]:
    """Three chunks in rerank (best-first) order, across two filings."""
    return [
        _retrieved(
            _make_chunk(section_key="item_7", chunk_index=3),
            score=0.9,
        ),
        _retrieved(
            _make_chunk(
                accession="0001045810-26-000021",
                ticker="NVDA",
                cik="0001045810",
                fiscal_year=2026,
                section_key="item_15",
                chunk_index=12,
                text="Revenue was $215,938 million for fiscal year 2026.",
            ),
            score=0.7,
        ),
        _retrieved(
            _make_chunk(section_key="item_1a", chunk_index=0, text="Risk factors."),
            score=0.4,
        ),
    ]
