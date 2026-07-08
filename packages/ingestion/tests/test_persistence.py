"""Persistence is idempotent — re-running the backfill inserts no duplicate rows.

Integration (needs Postgres): runs against the REAL migrated schema, so the
second insert conflicting proves the migration actually created the unique
constraints ON CONFLICT relies on. The savepoint-rollback db_session leaves dev
data untouched. A synthetic accession is used so the assertions can't be
perturbed by any real backfill rows already present.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from ingestion.persistence import persist_facts, persist_filings
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ingestion.models import Fact, Filing
from ingestion.submissions import ParsedFiling
from ingestion.xbrl import ParsedFact

pytestmark = pytest.mark.integration

_ACCN = "9999999999-99-999999"  # synthetic — cannot collide with real data

_FACT = ParsedFact(
    cik="0000320193",
    taxonomy="us-gaap",
    tag="Revenues",
    unit="USD",
    fiscal_year=2099,
    fiscal_period="FY",
    start_date=date(2098, 10, 1),
    end_date=date(2099, 9, 30),
    value=Decimal("123456789"),
    accession_number=_ACCN,
    form_type="10-K",
    frame=None,
)

_FILING = ParsedFiling(
    cik="0000320193",
    ticker="AAPL",
    accession_number=_ACCN,
    form_type="10-K",
    fiscal_year=2099,
    fiscal_period="FY",
    filed_date=date(2099, 11, 1),
    period_end_date=date(2099, 9, 30),
    primary_doc_url="https://example.test/doc.htm",
)


async def test_persist_facts_is_idempotent(db_session: AsyncSession) -> None:
    first = await persist_facts(db_session, [_FACT])
    second = await persist_facts(db_session, [_FACT])

    count = await db_session.scalar(
        select(func.count()).select_from(Fact).where(Fact.accession_number == _ACCN)
    )
    assert first == 1
    assert second == 0  # re-insert conflicts on the dedup constraint → skipped
    assert count == 1


async def test_persist_filings_is_idempotent(db_session: AsyncSession) -> None:
    first = await persist_filings(db_session, [_FILING])
    second = await persist_filings(db_session, [_FILING])

    count = await db_session.scalar(
        select(func.count()).select_from(Filing).where(Filing.accession_number == _ACCN)
    )
    assert first == 1
    assert second == 0
    assert count == 1


async def test_persist_empty_sequences_are_noops(db_session: AsyncSession) -> None:
    assert await persist_facts(db_session, []) == 0
    assert await persist_filings(db_session, []) == 0
