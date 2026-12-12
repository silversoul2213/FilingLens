"""Chunk-embedding backfill step (``_load_chunks``) — integration.

Seeds a synthetic filing + sections under a SYNTHETIC accession (so it is robust
to whatever the shared dev DB already holds), then asserts ``_load_chunks``
chunks each section's own text, embeds with the injected embedder, writes
SECTION-relative offsets, and is idempotent on a re-run. Uses ``FakeEmbedder``
sized to the real column width — no model download.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ingestion.backfill import _load_chunks
from ingestion.models import EMBEDDING_DIM, Chunk
from ingestion.parser import ParsedSection
from ingestion.persistence import (
    filing_ids_by_accession,
    persist_filings,
    persist_sections,
)
from ingestion.submissions import ParsedFiling
from retrieval.embedder import FakeEmbedder

pytestmark = pytest.mark.integration

# Synthetic accession — cannot collide with a real EDGAR accession, so this test
# is hermetic regardless of prior backfills committed to the shared dev DB.
_ACCESSION = "9999999999-99-999999"

# A long section (> the 350-token chunk window) so it splits into multiple
# chunks — the later ones have a NON-ZERO section-relative char_start, which is
# what makes the round-trip assertion below a real test of the rebasing rather
# than trivially true for a single chunk starting at 0.
_LONG_TEXT = " ".join(f"clause{i}" for i in range(400))

_SECTIONS = [
    ParsedSection(
        section_key="item_7",
        title="MD&A",
        char_start=1000,  # FILING-relative, as the sections table stores
        char_end=1000 + 59,
        text="net sales rose sharply on strong iphone and services demand",
    ),
    ParsedSection(
        section_key="item_1a",
        title="Risk Factors",
        char_start=5000,
        char_end=5000 + 60,
        text="risks include supply chain disruption and currency headwinds now",
    ),
    ParsedSection(
        section_key="item_1",
        title="Business",
        char_start=8000,
        char_end=8000 + len(_LONG_TEXT),
        text=_LONG_TEXT,
    ),
]


def _parsed_filing() -> ParsedFiling:
    return ParsedFiling(
        cik="9999999999",
        ticker="ZZ",
        accession_number=_ACCESSION,
        form_type="10-K",
        fiscal_year=2099,
        fiscal_period="FY",
        filed_date=date(2099, 1, 1),
        period_end_date=date(2099, 1, 1),
        primary_doc_url="http://example.invalid/doc.htm",
    )


async def _seed(session: AsyncSession) -> int:
    await persist_filings(session, [_parsed_filing()])
    filing_id = (await filing_ids_by_accession(session, [_ACCESSION]))[_ACCESSION]
    await persist_sections(session, filing_id, _SECTIONS)
    return filing_id


async def test_load_chunks_writes_section_relative_chunks(
    db_session: AsyncSession,
) -> None:
    filing_id = await _seed(db_session)

    n = await _load_chunks(db_session, [_parsed_filing()], FakeEmbedder(EMBEDDING_DIM))

    assert n > 0
    rows = (
        (
            await db_session.execute(
                select(Chunk)
                .where(Chunk.filing_id == filing_id)
                .order_by(Chunk.chunk_id)
            )
        )
        .scalars()
        .all()
    )
    assert rows
    section_text = {s.section_key: s.text for s in _SECTIONS}
    for chunk in rows:
        # Offsets are SECTION-relative: slicing the SECTION's own text (not the
        # filing's) must reproduce the chunk text verbatim.
        recovered = section_text[chunk.section_key][chunk.char_start : chunk.char_end]
        assert recovered == chunk.text
        assert len(chunk.embedding) == EMBEDDING_DIM
        assert chunk.section_id is not None
    # The long section split into >1 chunk, so at least one chunk starts at a
    # non-zero section offset — the round-trip above genuinely exercises rebasing,
    # not just the single-chunk char_start==0 case.
    assert any(c.char_start > 0 for c in rows)


async def test_load_chunks_is_idempotent(db_session: AsyncSession) -> None:
    await _seed(db_session)
    embedder = FakeEmbedder(EMBEDDING_DIM)

    first = await _load_chunks(db_session, [_parsed_filing()], embedder)
    second = await _load_chunks(db_session, [_parsed_filing()], embedder)

    assert first > 0
    assert second == 0  # ON CONFLICT (chunk_id) DO NOTHING


async def test_load_chunks_rebuild_re_inserts(db_session: AsyncSession) -> None:
    await _seed(db_session)
    embedder = FakeEmbedder(EMBEDDING_DIM)

    first = await _load_chunks(db_session, [_parsed_filing()], embedder)
    # rebuild=True deletes the filing's chunks first, so it re-inserts (not a no-op)
    # — the path used to re-embed with a new model without mixing vectors.
    rebuilt = await _load_chunks(db_session, [_parsed_filing()], embedder, rebuild=True)

    assert first > 0
    assert rebuilt == first


async def test_backfill_embeds_only_missing_chunks(db_session: AsyncSession) -> None:
    class RecordingEmbedder(FakeEmbedder):
        def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
            embedded.extend(texts)
            return super().embed_documents(texts)

    embedded: list[str] = []
    embedder = RecordingEmbedder(EMBEDDING_DIM)
    filing_id = await _seed(db_session)
    filings = [_parsed_filing()]
    await _load_chunks(db_session, filings, embedder)
    embedded.clear()

    assert await _load_chunks(db_session, filings, embedder) == 0
    assert embedded == []

    missing = await db_session.scalar(
        select(Chunk).where(Chunk.filing_id == filing_id, Chunk.chunk_index == 1)
    )
    assert missing is not None
    missing_text = missing.text
    await db_session.execute(delete(Chunk).where(Chunk.id == missing.id))
    assert await _load_chunks(db_session, filings, embedder) == 1
    assert embedded == [missing_text]
