"""Shared retrieval domain types — the seam between ingestion and retrieval.

The contract two parallel tracks build against (``docs/CONTRACT_DAY1.md`` §2):
ingestion produces ``Chunk`` rows, retrieval consumes them through the
``Embedder`` / ``Reranker`` / ``HybridSearcher`` protocols. Keeping these as
plain frozen dataclasses and ``Protocol``s — never SQLAlchemy models or a
concrete embedder — is deliberate: retrieval logic depends only on this module,
so every unit test runs offline against a ``FakeEmbedder`` and fixture chunks,
and the real models slot in behind the same seam.

FROZEN for Day 1 once committed: both tracks import from here and neither edits
it. A change goes through the contract doc first (§2), then this file.

Reconciled with ``packages/common`` conventions: the package ships ``py.typed``
so these annotations reach downstream mypy; ``Sequence`` is imported from
``collections.abc`` (``typing.Sequence`` is deprecated, ruff ``UP035``). No
money or datetime fields live here on purpose — XBRL ``Decimal`` values and
tz-aware UTC timestamps belong to the ``facts`` / ``filings`` rows Track A owns,
not to a retrieval chunk. ``score`` is a ranking ``float`` (relevance, not
money), so ``float`` is correct here.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class Chunk:
    """The atom of retrieval, and the unit of citation.

    ``filing_accession`` is what makes a citation possible: every chunk carries
    the SEC accession of the filing it came from, so an answer can point back to
    the exact source document. ``char_start`` / ``char_end`` index into the
    section's *normalized* text (not the raw filing), matching the ``sections``
    table spans Track A writes.
    """

    chunk_id: str
    filing_accession: str  # SEC accession, e.g. "0000320193-23-000106"
    ticker: str
    cik: str  # 10-digit zero-padded, e.g. "0000320193"
    form_type: str  # "10-K" | "10-Q"
    fiscal_year: int
    section_key: str  # canonical, e.g. "item_1a", "item_7"
    chunk_index: int
    text: str
    char_start: int  # offsets into the section's normalized text
    char_end: int
    token_count: int


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    """A ``Chunk`` with its retrieval score and optional per-signal ranks.

    ``score`` is the fused or rerank score (higher = better). ``dense_rank`` and
    ``lexical_rank`` are the 1-based ranks from each retrieval leg before fusion
    (``None`` if that leg did not surface the chunk), kept for debugging and an
    eventual dense-vs-hybrid ablation.
    """

    chunk: Chunk
    score: float  # fused or rerank score (higher = better)
    dense_rank: int | None = None
    lexical_rank: int | None = None


@dataclass(frozen=True, slots=True)
class SearchFilters:
    """Optional metadata filters narrowing a search to a subset of the corpus.

    All-``None`` means "search everything". Fiscal year is explicit (never a
    bare ``year``) so a fiscal≠calendar company cannot be filtered wrongly.
    """

    ticker: str | None = None
    form_type: str | None = None
    fiscal_year: int | None = None
    section_key: str | None = None


@runtime_checkable
class Embedder(Protocol):
    """Turns text into vectors.

    ``dimension`` is the embedding width ``D``; it must match the
    ``chunks.embedding`` column and its HNSW index. ``embed_documents`` and
    ``embed_query`` are split because a real bi-encoder may prefix them
    differently (e.g. bge query instruction).
    """

    dimension: int

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


@runtime_checkable
class Reranker(Protocol):
    """Reorders candidate chunks against the query.

    Returns the best ``top_k`` by relevance (typically a cross-encoder). The
    input order is not assumed meaningful; the output is sorted best-first.
    """

    def rerank(
        self, query: str, chunks: Sequence[RetrievedChunk], top_k: int
    ) -> list[RetrievedChunk]: ...


@runtime_checkable
class HybridSearcher(Protocol):
    """Retrieves the ``k`` best chunks for a query under ``filters``.

    Fuses a dense (pgvector) and a lexical (FTS) leg. The DB-backed
    implementation is wired at merge (late Day 1); unit tests exercise callers
    against a fake behind this protocol.
    """

    def search(
        self, query: str, filters: SearchFilters, k: int
    ) -> list[RetrievedChunk]: ...
