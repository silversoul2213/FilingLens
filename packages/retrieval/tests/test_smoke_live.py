"""Retrieval go/no-go smokes against the REAL backfilled index (live).

Marked ``live``: they need the real bge models AND a populated ``chunks`` table
(run ``make backfill`` first), so they are deselected from test-fast and CI. Run
explicitly::

    uv run --group models pytest packages/retrieval/tests/test_smoke_live.py -m live -s

Smoke 1 — an AAPL FY2023 revenue query, after real embed → hybrid search →
cross-encoder rerank, must surface the chunk holding the hand-verified figure
(383,285 = FY2023 net sales, $M) with a citation resolving to the FY2023 10-K.

Smoke 2 — the offset seam: a chunk's SECTION-relative span, rebased by its
section's FILING-relative start, must round-trip, and the rendered citation must
quote the text it claims.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from common.config import Settings
from common.retrieval_types import SearchFilters
from retrieval.bge import BgeEmbedder
from retrieval.db_search import DbHybridSearcher
from retrieval.reranker import CrossEncoderReranker, cross_encoder_scorer

pytestmark = pytest.mark.live

# Hand-verified from SEC XBRL (docs/PROJECT_FACTS.md): AAPL FY2023 revenue =
# 383,285,000,000, i.e. "383,285" in the 10-K's $-millions statements.
_AAPL_FY2023_ACCESSION = "0000320193-23-000106"
_AAPL_FY2023_REVENUE_MILLIONS = "383,285"


def test_aapl_fy2023_revenue_chunk_survives_rerank(sync_db_session: Session) -> None:
    settings = Settings()
    embedder = BgeEmbedder.from_settings(settings)
    searcher = DbHybridSearcher(sync_db_session, embedder)
    reranker = CrossEncoderReranker(
        cross_encoder_scorer(
            settings.reranker_model, max_length=settings.reranker_max_length
        )
    )

    query = "What was Apple's total net sales (revenue) in fiscal year 2023?"
    filters = SearchFilters(ticker="AAPL", fiscal_year=2023)
    fused = searcher.search(query, filters, k=50)
    top = reranker.rerank(query, fused, top_k=8)

    hits = [rc for rc in top if _AAPL_FY2023_REVENUE_MILLIONS in rc.chunk.text]
    assert hits, (
        f"AAPL FY2023 revenue ({_AAPL_FY2023_REVENUE_MILLIONS}) missing from "
        f"reranked top-{len(top)}: {[rc.chunk.chunk_id for rc in top]}"
    )
    hit = hits[0].chunk
    # Citation resolves to the correct filing + a real section span.
    assert hit.filing_accession == _AAPL_FY2023_ACCESSION
    assert hit.fiscal_year == 2023
    assert hit.section_key in {"item_7", "item_8"}
    # Render one citation for the eyeball (visible with -s).
    print(
        f"\n[CITATION] {hit.ticker} {hit.form_type} FY{hit.fiscal_year} "
        f"[{hit.filing_accession}:{hit.section_key}] "
        f"chars {hit.char_start}-{hit.char_end}\n"
        f"  … {hit.text[:240]} …"
    )


def test_offset_seam_round_trips_on_a_real_filing(sync_db_session: Session) -> None:
    # A chunk deep in a real multi-section filing: item_7 (MD&A) starts well past
    # filing offset 0, and we pick a chunk with a non-zero section-relative start,
    # so BOTH frames are non-trivial and the rebasing is genuinely exercised.
    row = (
        sync_db_session.execute(
            text(
                "SELECT c.chunk_id, c.char_start AS c_start, c.char_end AS c_end, "
                "c.text AS c_text, c.section_key, c.filing_accession, "
                "s.char_start AS s_start, s.text AS s_text "
                "FROM chunks c JOIN sections s ON s.id = c.section_id "
                "WHERE c.ticker = 'AAPL' AND c.fiscal_year = 2023 "
                "AND c.section_key = 'item_7' AND c.char_start > 0 "
                "ORDER BY c.chunk_id LIMIT 1"
            )
        )
        .mappings()
        .one()
    )

    c_start, c_end = row["c_start"], row["c_end"]
    s_start = row["s_start"]

    # 1) The load-bearing check: the SECTION-relative span is the text it claims.
    #    A filing-relative offset stored here (the contract §6 rebasing bug) would
    #    slice past the section (c_start ~113k > the ~15k-char section) and fail.
    assert row["s_text"][c_start:c_end] == row["c_text"]
    # 2) The span's width equals its text length.
    assert c_end - c_start == len(row["c_text"])
    # 3) Non-trivial: the section is deep in the filing and the chunk is mid-section,
    #    so the rebasing genuinely matters (not a section starting at filing offset 0).
    assert s_start > 0
    assert c_start > 0

    # Rebase to FILING coordinates for the rendered citation (offset ± section start).
    filing_start = s_start + c_start
    filing_end = s_start + c_end

    # Render the citation for the eyeball: the quoted span must read as real 10-K text.
    print(
        f"\n[OFFSET CITATION] [{row['filing_accession']}:{row['section_key']}] "
        f"filing chars {filing_start}-{filing_end} "
        f"(section-relative {c_start}-{c_end})\n"
        f"  QUOTED: … {row['c_text'][:240]} …"
    )


# NVDA presents its financial statements under Part IV Item 15 (its Item 8 is a
# cross-reference pointer), so this smoke — the acceptance check for the section
# parser fix + NVDA re-ingest — must surface the revenue figure from an item_15
# (or item_8) chunk. Hand-read from the FY2026 Consolidated Statements of Income
# ($ in millions): Revenue 215,938 (FY2026) / 130,497 (FY2025) / 60,922 (FY2024).
_NVDA_FY2026_ACCESSION = "0001045810-26-000021"
_NVDA_FY2026_REVENUE_MILLIONS = "215,938"


def test_nvda_fy2026_revenue_chunk_survives_rerank(sync_db_session: Session) -> None:
    settings = Settings()
    embedder = BgeEmbedder.from_settings(settings)
    searcher = DbHybridSearcher(sync_db_session, embedder)
    reranker = CrossEncoderReranker(
        cross_encoder_scorer(
            settings.reranker_model, max_length=settings.reranker_max_length
        )
    )

    query = "What was NVIDIA's total revenue in fiscal year 2026?"
    filters = SearchFilters(ticker="NVDA", fiscal_year=2026)
    fused = searcher.search(query, filters, k=50)
    top = reranker.rerank(query, fused, top_k=8)

    hits = [rc for rc in top if _NVDA_FY2026_REVENUE_MILLIONS in rc.chunk.text]
    assert hits, (
        f"NVDA FY2026 revenue ({_NVDA_FY2026_REVENUE_MILLIONS}) missing from "
        f"reranked top-{len(top)}: {[rc.chunk.chunk_id for rc in top]} — the "
        "financial statements must be indexed (Item 15), not dropped as a stub"
    )
    hit = hits[0].chunk
    assert hit.filing_accession == _NVDA_FY2026_ACCESSION
    assert hit.fiscal_year == 2026
    # Financials live under Part IV Item 15 for NVDA; Item 8 is the pointer.
    assert hit.section_key in {"item_8", "item_15"}
    print(
        f"\n[CITATION] {hit.ticker} {hit.form_type} FY{hit.fiscal_year} "
        f"[{hit.filing_accession}:{hit.section_key}] "
        f"chars {hit.char_start}-{hit.char_end}\n"
        f"  … {hit.text[:240]} …"
    )
