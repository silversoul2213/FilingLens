"""SQLAlchemy ORM models for the ingested schema (CONTRACT_DAY1.md §3).

Track A owns these tables and their one Alembic migration today. The models live
in ``ingestion`` (the data producer) so it stays a self-contained library; the
Alembic env in ``apps/api`` imports ``Base`` from here for autogenerate. Money /
XBRL values are ``Numeric`` (Decimal, unbounded — raw units, never scaled or
floated); timestamps are timezone-aware UTC; fiscal vs calendar is explicit in
column names.

``chunks`` (retrieval unit: pgvector dense + Postgres FTS) is wired here at the
late-day merge, the point at which Track A owns the schema and connects the
retrieval logic to real rows.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# bge-small-en-v1.5 output width. This literal is the single pinned dimension for
# the chunks.embedding column; it MUST equal common Settings.embedding_dimension
# (a guard test in tests/test_models.py enforces that, and that the column is
# sized to it). The chunks migration's vector(384) is an immutable snapshot pinned
# to this same value at write time — a width change means a NEW migration.
EMBEDDING_DIM = 384


class Base(DeclarativeBase):
    """Declarative base for all ingested tables."""


class Filing(Base):
    """One fetched filing (10-K in the thin slice)."""

    __tablename__ = "filings"

    id: Mapped[int] = mapped_column(primary_key=True)
    cik: Mapped[str]
    ticker: Mapped[str]
    accession_number: Mapped[str] = mapped_column(unique=True)
    form_type: Mapped[str]
    fiscal_year: Mapped[int]
    fiscal_period: Mapped[str]
    filed_date: Mapped[date]
    period_end_date: Mapped[date]
    primary_doc_url: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class FilingAmendment(Base):
    """Amendments observed in submissions, retained for audit by accession."""

    __tablename__ = "filing_amendments"

    accession_number: Mapped[str] = mapped_column(primary_key=True)
    cik: Mapped[str]
    ticker: Mapped[str]
    form_type: Mapped[str]
    filed_date: Mapped[date]
    period_end_date: Mapped[date | None]
    primary_doc_url: Mapped[str | None]


class Section(Base):
    """A canonical section of a filing; spans index into normalized filing text."""

    __tablename__ = "sections"
    __table_args__ = (
        # One row per (filing, section_key) so a re-parse/backfill is idempotent.
        UniqueConstraint("filing_id", "section_key", name="uq_sections_filing_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"))
    section_key: Mapped[str]
    title: Mapped[str]
    char_start: Mapped[int]
    char_end: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Fact(Base):
    """A normalized XBRL fact (powers citations + the Day-3 verifier)."""

    __tablename__ = "facts"
    __table_args__ = (
        # Dedup: one fact per (filing, concept, period, unit). See xbrl.py — the
        # period-derived fiscal_year keeps a filing's comparative years distinct.
        UniqueConstraint(
            "accession_number",
            "taxonomy",
            "tag",
            "fiscal_year",
            "fiscal_period",
            "unit",
            name="uq_facts_accession_concept_period",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    cik: Mapped[str]
    taxonomy: Mapped[str]
    tag: Mapped[str]
    unit: Mapped[str]
    fiscal_year: Mapped[int]
    fiscal_period: Mapped[str]
    start_date: Mapped[date | None]
    end_date: Mapped[date]
    value: Mapped[Decimal] = mapped_column(Numeric)  # raw units, unbounded, no scaling
    accession_number: Mapped[str]
    form_type: Mapped[str]
    frame: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Chunk(Base):
    """A retrieval unit: a section sliced into an embedded, FTS-indexed span.

    ``char_start``/``char_end`` are SECTION-relative — offsets into the section's
    own normalized text, matching ``common.retrieval_types.Chunk`` — NOT
    filing-relative like ``sections.char_start``. Citation resolution rebases to
    filing coordinates via ``section.char_start + chunk.char_start``.
    """

    __tablename__ = "chunks"
    __table_args__ = (
        Index(
            "ix_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("ix_chunks_tsv_gin", "tsv", postgresql_using="gin"),
        Index(
            "ix_chunks_filing_scope",
            "ticker",
            "fiscal_year",
            "form_type",
            "section_key",
        ),
        Index("ix_chunks_filing_id", "filing_id"),
        Index("ix_chunks_section_id", "section_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Stable natural key (``{accession}:{section_key}:{index}``); backfill inserts
    # ON CONFLICT (chunk_id) DO NOTHING for idempotency.
    chunk_id: Mapped[str] = mapped_column(unique=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"))
    section_id: Mapped[int] = mapped_column(ForeignKey("sections.id"))
    filing_accession: Mapped[str]
    ticker: Mapped[str]
    cik: Mapped[str]
    form_type: Mapped[str]
    fiscal_year: Mapped[int]
    section_key: Mapped[str]
    chunk_index: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    char_start: Mapped[int]
    char_end: Mapped[int]
    # WHITESPACE-token count (the chunker's budget unit), NOT bge subword length —
    # do not use for model max-length decisions; the reranker re-counts with the
    # real tokenizer (and warns) since subwords run ~1.3-1.5x higher.
    token_count: Mapped[int]
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    # FTS lexical leg: a STORED generated tsvector Postgres keeps in lockstep with
    # ``text``, so the DB-backed searcher's FTS query needs no write-time upkeep.
    tsv: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', text)", persisted=True)
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
