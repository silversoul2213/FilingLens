"""Persist parsed rows to Postgres, idempotently.

Bulk ``INSERT ... ON CONFLICT DO NOTHING`` keyed on each table's unique
constraint, so a re-run of the backfill adds no duplicate rows. Inserts are
batched: asyncpg caps a statement at 32767 bind parameters, and a company's full
XBRL history is thousands of facts, so rows are chunked to stay under the cap.
Each function returns the number of rows actually written (conflicts skipped).
Track A owns all DB writes today; these are the only writers.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict
from typing import Any, cast

from sqlalchemy import CursorResult, delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ingestion.models import Base, Chunk, Fact, Filing, FilingAmendment, Section
from ingestion.parser import ParsedSection
from ingestion.submissions import ParsedAmendment, ParsedFiling
from ingestion.xbrl import ParsedFact

# Widest table (facts) has 12 columns; 1000 rows/insert = 12k params, safely under
# asyncpg's 32767 bind-parameter ceiling.
_MAX_ROWS_PER_INSERT = 1000

# The columns of the facts dedup UNIQUE constraint (uq_facts_accession_concept_period).
_FactKey = tuple[str, str, str, int, str, str]


def _fact_dedup_key(fact: ParsedFact) -> _FactKey:
    return (
        fact.accession_number,
        fact.taxonomy,
        fact.tag,
        fact.fiscal_year,
        fact.fiscal_period,
        fact.unit,
    )


def _reject_in_batch_collisions(facts: Sequence[ParsedFact]) -> None:
    """Fail loudly if two facts map to one DB unique tuple within a single batch.

    ON CONFLICT DO NOTHING does not raise on an in-batch duplicate conflict target
    — it silently keeps one row and drops the other. The parser's dedup key
    (accn, tag, unit, start, end) is finer than this DB constraint (which uses the
    period-derived fiscal_year and a constant "FY"), so a widened scope could
    yield such a pair. Turn that silent fact-drop into an error rather than a
    quietly-missing number. Cannot fire for the pinned universe (one FY-end per
    calendar year each), but the guard makes the invariant explicit.
    """
    seen: set[_FactKey] = set()
    for fact in facts:
        key = _fact_dedup_key(fact)
        if key in seen:
            raise ValueError(
                f"two facts collide on the facts unique key {key} within one batch "
                "— ON CONFLICT DO NOTHING would silently drop one"
            )
        seen.add(key)


def _reject_in_batch_section_collisions(sections: Sequence[ParsedSection]) -> None:
    """Fail loudly if two sections in one filing's batch share a section_key.

    persist_sections inserts ON CONFLICT (filing_id, section_key) DO NOTHING for
    cross-run idempotency, but that same clause silently keeps one row and drops
    the other on an in-batch duplicate — the exact failure that starved NVDA,
    where a fooled parser emitted the same key for a stub and for the real 100k+
    block and the stub won. The fixed parser never emits duplicates; this guard
    makes that an enforced invariant instead of a silent data loss.
    """
    seen: set[str] = set()
    for section in sections:
        if section.section_key in seen:
            raise ValueError(
                f"two sections collide on the sections unique key "
                f"{section.section_key!r} within one filing's batch — "
                "ON CONFLICT DO NOTHING would silently drop one"
            )
        seen.add(section.section_key)


async def _bulk_insert_ignore(
    session: AsyncSession,
    table: type[Base],
    rows: list[dict[str, Any]],
    **conflict: Any,
) -> int:
    """Insert rows in param-cap-safe chunks, skipping conflicts; return count."""
    total = 0
    for start in range(0, len(rows), _MAX_ROWS_PER_INSERT):
        chunk = rows[start : start + _MAX_ROWS_PER_INSERT]
        stmt = pg_insert(table).values(chunk).on_conflict_do_nothing(**conflict)
        result = await session.execute(stmt)
        # execute() is typed Result[Any]; DML yields a CursorResult whose rowcount
        # is the ON CONFLICT-adjusted inserted count.
        total += cast("CursorResult[Any]", result).rowcount
    return total


async def persist_amendments(
    session: AsyncSession, amendments: Sequence[ParsedAmendment]
) -> int:
    return await _bulk_insert_ignore(
        session,
        FilingAmendment,
        [asdict(a) for a in amendments],
        index_elements=["accession_number"],
    )


async def persist_filings(
    session: AsyncSession, filings: Sequence[ParsedFiling]
) -> int:
    """Insert filings, skipping any whose accession_number already exists."""
    if not filings:
        return 0
    rows = [
        {
            "cik": f.cik,
            "ticker": f.ticker,
            "accession_number": f.accession_number,
            "form_type": f.form_type,
            "fiscal_year": f.fiscal_year,
            "fiscal_period": f.fiscal_period,
            "filed_date": f.filed_date,
            "period_end_date": f.period_end_date,
            "primary_doc_url": f.primary_doc_url,
        }
        for f in filings
    ]
    return await _bulk_insert_ignore(
        session, Filing, rows, index_elements=["accession_number"]
    )


async def persist_facts(session: AsyncSession, facts: Sequence[ParsedFact]) -> int:
    """Insert facts, skipping any that collide on the dedup unique constraint."""
    if not facts:
        return 0
    _reject_in_batch_collisions(facts)
    rows = [
        {
            "cik": f.cik,
            "taxonomy": f.taxonomy,
            "tag": f.tag,
            "unit": f.unit,
            "fiscal_year": f.fiscal_year,
            "fiscal_period": f.fiscal_period,
            "start_date": f.start_date,
            "end_date": f.end_date,
            "value": f.value,
            "accession_number": f.accession_number,
            "form_type": f.form_type,
            "frame": f.frame,
        }
        for f in facts
    ]
    return await _bulk_insert_ignore(
        session, Fact, rows, constraint="uq_facts_accession_concept_period"
    )


async def persist_sections(
    session: AsyncSession, filing_id: int, sections: Sequence[ParsedSection]
) -> int:
    """Insert a filing's sections, skipping any (filing_id, section_key) present."""
    if not sections:
        return 0
    _reject_in_batch_section_collisions(sections)
    rows = [
        {
            "filing_id": filing_id,
            "section_key": s.section_key,
            "title": s.title,
            "char_start": s.char_start,
            "char_end": s.char_end,
            "text": s.text,
        }
        for s in sections
    ]
    return await _bulk_insert_ignore(
        session, Section, rows, constraint="uq_sections_filing_key"
    )


async def filing_ids_by_accession(
    session: AsyncSession, accessions: Sequence[str]
) -> dict[str, int]:
    """Map accession_number → filings.id for the accessions that are present."""
    if not accessions:
        return {}
    stmt = select(Filing.accession_number, Filing.id).where(
        Filing.accession_number.in_(accessions)
    )
    rows = (await session.execute(stmt)).tuples().all()
    return dict(rows)


async def persist_chunks(session: AsyncSession, rows: list[dict[str, Any]]) -> int:
    """Insert chunk rows, skipping any whose chunk_id already exists.

    ``ON CONFLICT (chunk_id) DO NOTHING`` keeps an existing chunk AS-IS. Since
    ``chunk_id`` is ``{accession}:{section_key}:{index}``, re-ingesting a filing
    whose section text CHANGED would leave the stale text/embedding in place —
    safe for the frozen, immutable 5-company universe, but a re-embed (new model
    or changed content) must go through the ``--rebuild-chunks`` path.
    """
    if not rows:
        return 0
    return await _bulk_insert_ignore(session, Chunk, rows, index_elements=["chunk_id"])


async def filings_with_sections(
    session: AsyncSession, filing_ids: Sequence[int]
) -> set[int]:
    stmt = select(Section.filing_id).where(Section.filing_id.in_(filing_ids)).distinct()
    return set(await session.scalars(stmt))


async def chunk_ids_for_filing(session: AsyncSession, filing_id: int) -> set[str]:
    stmt = select(Chunk.chunk_id).where(Chunk.filing_id == filing_id)
    return set(await session.scalars(stmt))


async def sections_for_filing(session: AsyncSession, filing_id: int) -> list[Section]:
    """Return a filing's persisted sections, ordered by id (insertion order)."""
    stmt = select(Section).where(Section.filing_id == filing_id).order_by(Section.id)
    return list((await session.execute(stmt)).scalars().all())


async def delete_chunks_for_filing(session: AsyncSession, filing_id: int) -> int:
    """Delete a filing's chunks (the rebuild-index path); return the count removed."""
    result = await session.execute(delete(Chunk).where(Chunk.filing_id == filing_id))
    return cast("CursorResult[Any]", result).rowcount


async def delete_sections_for_filing(session: AsyncSession, filing_id: int) -> int:
    """Delete a filing's sections (the rebuild-sections path); return the count.

    The chunks.section_id FK blocks deleting a section that still has chunks
    (no ``ondelete`` ⇒ Postgres NO ACTION), so callers must delete the filing's
    chunks first (delete_chunks_for_filing).
    """
    result = await session.execute(
        delete(Section).where(Section.filing_id == filing_id)
    )
    return cast("CursorResult[Any]", result).rowcount
