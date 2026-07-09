"""Persistence is idempotent — re-running the backfill inserts no duplicate rows.

Integration (needs Postgres): runs against the REAL migrated schema, so the
second insert conflicting proves the migration actually created the unique
constraints ON CONFLICT relies on. The savepoint-rollback db_session leaves dev
data untouched. A synthetic accession is used so the assertions can't be
perturbed by any real backfill rows already present.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import cast

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ingestion.models import Fact, Filing, Section
from ingestion.parser import ParsedSection
from ingestion.persistence import (
    _reject_in_batch_collisions,
    _reject_in_batch_section_collisions,
    delete_sections_for_filing,
    filing_ids_by_accession,
    persist_facts,
    persist_filings,
    persist_sections,
)
from ingestion.submissions import ParsedFiling
from ingestion.xbrl import ParsedFact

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


@pytest.mark.integration
async def test_persist_facts_is_idempotent(db_session: AsyncSession) -> None:
    first = await persist_facts(db_session, [_FACT])
    second = await persist_facts(db_session, [_FACT])

    count = await db_session.scalar(
        select(func.count()).select_from(Fact).where(Fact.accession_number == _ACCN)
    )
    assert first == 1
    assert second == 0  # re-insert conflicts on the dedup constraint → skipped
    assert count == 1


@pytest.mark.integration
async def test_persist_filings_is_idempotent(db_session: AsyncSession) -> None:
    first = await persist_filings(db_session, [_FILING])
    second = await persist_filings(db_session, [_FILING])

    count = await db_session.scalar(
        select(func.count()).select_from(Filing).where(Filing.accession_number == _ACCN)
    )
    assert first == 1
    assert second == 0
    assert count == 1


@pytest.mark.integration
async def test_persist_empty_sequences_are_noops(db_session: AsyncSession) -> None:
    assert await persist_facts(db_session, []) == 0
    assert await persist_filings(db_session, []) == 0
    assert await persist_sections(db_session, 1, []) == 0
    assert await filing_ids_by_accession(db_session, []) == {}


@pytest.mark.integration
async def test_persist_facts_batches_beyond_asyncpg_param_limit(
    db_session: AsyncSession,
) -> None:
    # asyncpg caps bind params at 32767; facts has 12 columns, so a single insert
    # of >~2730 rows overflows it. persist_facts must batch. (The live backfill
    # tripped this — thousands of annual facts per company.)
    facts = [
        replace(_FACT, accession_number=f"9999999999-99-{i:06d}") for i in range(3000)
    ]

    inserted = await persist_facts(db_session, facts)

    assert inserted == 3000


def test_persist_facts_rejects_in_batch_collision() -> None:
    # Two facts that differ only by period (start/end) but share the DB unique
    # tuple (accn, taxonomy, tag, fiscal_year, fiscal_period, unit): ON CONFLICT
    # DO NOTHING would silently drop one, so persistence must reject the batch.
    # Offline — the guard fires before any DB access.
    clash = replace(_FACT, start_date=date(2098, 9, 27), end_date=date(2099, 9, 29))

    with pytest.raises(ValueError, match="collide on the facts unique key"):
        _reject_in_batch_collisions([_FACT, clash])


_SECTION = ParsedSection(
    section_key="item_1",
    title="Business",
    char_start=0,
    char_end=5,
    text="Hello",
)


@pytest.mark.integration
async def test_persist_sections_is_idempotent(db_session: AsyncSession) -> None:
    await persist_filings(db_session, [_FILING])
    filing_id = (await filing_ids_by_accession(db_session, [_ACCN]))[_ACCN]

    first = await persist_sections(db_session, filing_id, [_SECTION])
    second = await persist_sections(db_session, filing_id, [_SECTION])

    count = await db_session.scalar(
        select(func.count()).select_from(Section).where(Section.filing_id == filing_id)
    )
    assert first == 1
    assert second == 0  # re-insert conflicts on uq_sections_filing_key → skipped
    assert count == 1


@pytest.mark.integration
async def test_delete_sections_for_filing_removes_them(
    db_session: AsyncSession,
) -> None:
    await persist_filings(db_session, [_FILING])
    filing_id = (await filing_ids_by_accession(db_session, [_ACCN]))[_ACCN]
    await persist_sections(db_session, filing_id, [_SECTION])

    removed = await delete_sections_for_filing(db_session, filing_id)

    count = await db_session.scalar(
        select(func.count()).select_from(Section).where(Section.filing_id == filing_id)
    )
    assert removed == 1
    assert count == 0


def test_persist_sections_rejects_in_batch_collision() -> None:
    # Two sections sharing (filing_id, section_key): ON CONFLICT DO NOTHING would
    # silently drop one — exactly the bug that starved NVDA — so persistence must
    # reject the batch before any DB access.
    clash = replace(_SECTION, char_start=5, char_end=10, text="World")

    with pytest.raises(ValueError, match="collide on the sections unique key"):
        _reject_in_batch_section_collisions([_SECTION, clash])


async def test_persist_sections_itself_raises_on_duplicate_key_batch() -> None:
    # WIRING: the guard must fire inside persist_sections, before any DB access —
    # the session is a plain object() that would explode on first touch, so this
    # also proves the rejection happens client-side. Unwiring the guard call
    # (leaving only the helper) must fail this test.
    clash = replace(_SECTION, char_start=5, char_end=10, text="World")
    untouchable = cast(AsyncSession, object())

    with pytest.raises(ValueError, match="collide on the sections unique key"):
        await persist_sections(untouchable, 1, [_SECTION, clash])
