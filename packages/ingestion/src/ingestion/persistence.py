"""Persist parsed rows to Postgres, idempotently.

Bulk ``INSERT ... ON CONFLICT DO NOTHING`` keyed on each table's unique
constraint, so a re-run of the backfill adds no duplicate rows. Each function
returns the number of rows actually inserted (conflicts are skipped, not counted).
Track A owns all DB writes today; these are the only writers.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, cast

from sqlalchemy import CursorResult
from sqlalchemy.dialects.postgresql import Insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ingestion.models import Fact, Filing
from ingestion.submissions import ParsedFiling
from ingestion.xbrl import ParsedFact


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
