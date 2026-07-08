"""Persist parsed rows to Postgres, idempotently.

Bulk ``INSERT ... ON CONFLICT DO NOTHING`` keyed on each table's unique
constraint, so a re-run of the backfill adds no duplicate rows. Each insert
returns the number of rows actually written (conflicts are skipped, not counted).
Track A owns all DB writes today; these are the only writers.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, cast

from sqlalchemy import CursorResult, select
from sqlalchemy.dialects.postgresql import Insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ingestion.models import Fact, Filing, Section
from ingestion.parser import ParsedSection
from ingestion.submissions import ParsedFiling
from ingestion.xbrl import ParsedFact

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


async def _execute_insert(session: AsyncSession, stmt: Insert) -> int:
    """Run an insert and return the rows actually written (conflicts excluded)."""
    result = await session.execute(stmt)
    # execute() is typed Result[Any]; a DML statement yields a CursorResult, whose
    # rowcount is the ON CONFLICT-adjusted inserted count.
    return cast("CursorResult[Any]", result).rowcount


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
    stmt = (
        pg_insert(Filing)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["accession_number"])
    )
    return await _execute_insert(session, stmt)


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
    stmt = (
        pg_insert(Fact)
        .values(rows)
        .on_conflict_do_nothing(constraint="uq_facts_accession_concept_period")
    )
    return await _execute_insert(session, stmt)


async def persist_sections(
    session: AsyncSession, filing_id: int, sections: Sequence[ParsedSection]
) -> int:
    """Insert a filing's sections, skipping any (filing_id, section_key) present."""
    if not sections:
        return 0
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
    stmt = (
        pg_insert(Section)
        .values(rows)
        .on_conflict_do_nothing(constraint="uq_sections_filing_key")
    )
    return await _execute_insert(session, stmt)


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
