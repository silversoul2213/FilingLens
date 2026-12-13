"""Score the Phase 1 section and XBRL references against the local corpus."""

from __future__ import annotations

import asyncio
import json
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from common.config import get_settings
from ingestion.models import Fact, Filing, Section

_FIXTURES = (
    Path(__file__).resolve().parents[1] / "packages/ingestion/tests/fixtures/phase1"
)


def _references(name: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (_FIXTURES / name).read_text().splitlines()]


async def _score_sections(session: AsyncSession) -> tuple[int, int]:
    references = _references("sections.jsonl")
    accessions = {row["accession"] for row in references}
    keys = {(row["accession"], row["key"]) for row in references}
    if len(accessions) < 10 or len(keys) != len(references):
        raise ValueError(
            "Section references require unique keys across 10 or more filings"
        )
    records = await session.execute(
        select(Filing.accession_number, Section)
        .join(Section, Section.filing_id == Filing.id)
        .where(Filing.accession_number.in_(accessions))
    )
    sections = {(accession, row.section_key): row for accession, row in records}
    hits = 0
    for ref in references:
        key = (ref["accession"], ref["key"])
        section = sections.get(key)
        if section is None:
            print(f"Missing section {key}")
            continue
        actual = (
            section.char_start,
            section.char_end,
            sha256(section.text.encode()).hexdigest(),
        )
        expected = (ref["start"], ref["end"], ref["sha256"])
        if actual != expected:
            print(f"Section mismatch {key}: expected {expected[:2]}, got {actual[:2]}")
            continue
        hits += 1
    return hits, len(references)


async def _score_facts(session: AsyncSession) -> tuple[int, int]:
    references = _references("facts.jsonl")
    accessions = {row["accession"] for row in references}
    if len({row["ticker"] for row in references}) < 2:
        raise ValueError("Fact references require at least two issuers")
    facts = await session.execute(
        select(Fact, Filing.ticker)
        .join(Filing, Filing.accession_number == Fact.accession_number)
        .where(Fact.accession_number.in_(accessions), Fact.taxonomy == "us-gaap")
    )
    values = {
        (
            f.accession_number,
            ticker,
            f.fiscal_period,
            f.tag,
            f.unit,
            f.start_date,
            f.end_date,
        ): f.value
        for f, ticker in facts
    }
    hits = 0
    seen = set()
    for ref in references:
        key = (
            ref["accession"],
            ref["ticker"],
            ref["period"],
            ref["tag"],
            ref["unit"],
            date.fromisoformat(ref["start"]) if ref["start"] else None,
            date.fromisoformat(ref["end"]),
        )
        if key in seen:
            raise ValueError(f"Duplicate fact reference {key}")
        seen.add(key)
        expected = Decimal(ref["value"])
        actual = values.get(key)
        if actual != expected:
            print(f"Fact mismatch {key}: expected {expected}, got {actual}")
            continue
        hits += 1
    return hits, len(references)


async def _run() -> bool:
    engine = create_async_engine(get_settings().database_url)
    try:
        async with AsyncSession(engine) as session:
            sections, section_count = await _score_sections(session)
            facts, fact_count = await _score_facts(session)
    finally:
        await engine.dispose()
    print(f"Section boundaries and SHA-256: {sections}/{section_count} (target 95%)")
    print(f"XBRL period, unit, and value: {facts}/{fact_count} (target 98%)")
    return (
        section_count >= 50
        and sections * 100 >= 95 * section_count
        and fact_count >= 40
        and facts * 100 >= 98 * fact_count
    )


if __name__ == "__main__":
    raise SystemExit(0 if asyncio.run(_run()) else 1)
