"""SQLAlchemy ORM models for the ingested schema (CONTRACT_DAY1.md §3).

Track A owns these tables and their one Alembic migration today. The models live
in ``ingestion`` (the data producer) so it stays a self-contained library; the
Alembic env in ``apps/api`` imports ``Base`` from here for autogenerate. Money /
XBRL values are ``Numeric`` (Decimal, unbounded — raw units, never scaled or
floated); timestamps are timezone-aware UTC; fiscal vs calendar is explicit in
column names.

``chunks`` (retrieval, pgvector) is deliberately absent — it is wired at the
late-day merge, not by Track A today.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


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
