"""Live /ask pipeline smoke: REAL retrieval (bge embedder + DbHybridSearcher +
cross-encoder over the backfilled corpus) through the AnswerService, with the
grounded-extractive fake model — zero Anthropic calls.

This is the /ask-level regression guard for NVDA's item_15 financials: if the
index loses the statements, retrieval stops surfacing 215,938 and the grounded
model can no longer echo it. Run explicitly after `make backfill`:

    uv run --group models pytest apps/api/tests/test_ask_live.py -m live -s
"""

from __future__ import annotations

import re
from collections.abc import Iterator

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from agents.synthesizer import ModelReply
from agents.testing import GroundedExtractiveAnswerModel
from api.deps import get_answer_model
from api.repos.retrieval import ThreadpoolRetriever, build_sync_pipeline
from api.services.ask import AnswerService
from common.config import Settings
from common.retrieval_types import HybridSearcher, SearchFilters

pytestmark = pytest.mark.live

AAPL_ACCESSION = "0000320193-23-000106"
NVDA_ACCESSION = "0001045810-26-000021"


@pytest.fixture(scope="module")
def live_service(require_db: None) -> Iterator[AnswerService]:
    # Live glue mirrors deps.py wiring; imports stay inside the fixture so
    # collecting this module never touches sentence-transformers.
    from retrieval.bge import BgeEmbedder
    from retrieval.db_search import DbHybridSearcher
    from retrieval.reranker import CrossEncoderReranker, cross_encoder_scorer

    settings = Settings()
    embedder = BgeEmbedder.from_settings(settings)
    reranker = CrossEncoderReranker(
        cross_encoder_scorer(
            settings.reranker_model, max_length=settings.reranker_max_length
        )
    )
    dsn = make_url(settings.database_url).set(drivername="postgresql+psycopg")
    engine = create_engine(dsn, pool_pre_ping=True)
    session_factory = sessionmaker(engine, expire_on_commit=False)

    def make_searcher(session: Session) -> HybridSearcher:
        return DbHybridSearcher(
            session, embedder, candidate_k=settings.answer_candidate_k
        )

    pipeline = build_sync_pipeline(
        session_factory,
        make_searcher=make_searcher,
        get_reranker=lambda: reranker,
        candidate_k=settings.answer_candidate_k,
    )
    service = AnswerService(
        ThreadpoolRetriever(pipeline),
        GroundedExtractiveAnswerModel(),
        top_k=settings.answer_top_k,
        max_context_chunks=settings.answer_max_context_chunks,
    )
    yield service
    engine.dispose()


async def test_live_aapl_fy2023_revenue_flows_through_the_ask_pipeline(
    live_service: AnswerService,
) -> None:
    # Hand-verified against XBRL (Day-1 smoke): AAPL FY2023 total net sales
    # 383,285 ($M), accession 0000320193-23-000106.
    outcome = await live_service.ask(
        "What was Apple's total net sales in fiscal 2023?",
        SearchFilters(ticker="AAPL", fiscal_year=2023),
    )

    assert outcome.result.status == "answered"
    assert "383,285" in (outcome.result.answer or "")
    cited = [c for c in outcome.result.citations if "383,285" in c.quote]
    assert cited, "the figure must come from a cited chunk"
    assert cited[0].filing_accession == AAPL_ACCESSION


async def test_live_nvda_fy2026_revenue_surfaces_item_15_financials(
    live_service: AnswerService,
) -> None:
    # Hand-verified against XBRL: NVDA FY2026 revenue 215,938 ($M). Financials
    # live under item_15 (item_8 is a cross-reference pointer) — this guards
    # the fixed section-parser regression at the /ask pipeline level.
    outcome = await live_service.ask(
        "What was NVIDIA's total revenue in fiscal year 2026?",
        SearchFilters(ticker="NVDA", fiscal_year=2026),
    )

    assert outcome.result.status == "answered"
    assert "215,938" in (outcome.result.answer or "")
    cited = [c for c in outcome.result.citations if "215,938" in c.quote]
    assert cited, "the figure must come from a cited chunk"
    assert cited[0].filing_accession == NVDA_ACCESSION
    # Strict on purpose: in this filing the statements live under item_15 and
    # item_8 is a 206-char pointer that cannot carry the revenue table. If the
    # parser regression returned, this must fail — do not loosen back to a set.
    assert cited[0].section_key == "item_15"


async def test_live_unanswerable_fiscal_year_abstains(
    live_service: AnswerService,
) -> None:
    outcome = await live_service.ask(
        "What was Apple's total net sales in fiscal 1999?",
        SearchFilters(ticker="AAPL", fiscal_year=1999),
    )

    assert outcome.result.status == "abstained"
    assert outcome.result.abstain_reason == "no_chunks"


async def test_live_http_verifies_nvidia_revenue_from_the_xbrl_ledger(
    app: FastAPI, client: httpx.AsyncClient, require_db: None
) -> None:
    class NvidiaAnswerModel:
        async def generate(self, *, system: str, user: str) -> ModelReply:
            for tag, excerpt in re.findall(
                r"^\[([^\[\]]+)\]\n(.*?)(?=\n\n\[|\n</context>)", user, re.M | re.S
            ):
                if (
                    tag.startswith(f"{NVDA_ACCESSION}:item_15:")
                    and "215,938" in excerpt
                ):
                    return ModelReply(
                        text=f"NVDA revenue in FY2026 was $215,938 million. [{tag}]",
                        model="live-retrieval-fixture",
                        input_tokens=0,
                        output_tokens=0,
                        stop_reason="end_turn",
                    )
            raise AssertionError("The retrieved context did not carry the figure")

    app.dependency_overrides[get_answer_model] = NvidiaAnswerModel
    async with app.router.lifespan_context(app):
        response = await client.post(
            "/ask",
            json={
                "question": "What was NVIDIA's total revenue in fiscal year 2026?",
                "filters": {"ticker": "NVDA", "fiscal_year": 2026},
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert body["citations"][0]["accession"] == NVDA_ACCESSION
    assert body["citations"][0]["section_key"] == "item_15"
    assert body["claims"][0]["fact"] == {
        "value": "215938000000",
        "unit": "USD",
        "taxonomy": "us-gaap",
        "tag": "Revenues",
        "period_end": "2026-01-25",
    }


async def test_live_fact_reader_normalizes_sec_eps_unit(require_db: None) -> None:
    from datetime import date
    from decimal import Decimal

    from api.db import build_engine, make_sessionmaker
    from api.repos.facts import SqlFactReader

    engine = build_engine(Settings().database_url)
    try:
        fact = await SqlFactReader(make_sessionmaker(engine)).annual_fact(
            AAPL_ACCESSION, "AAPL", 2023, "diluted earnings per share"
        )
    finally:
        await engine.dispose()

    # Provenance: companyfacts_aapl.json, EarningsPerShareDiluted, USD/shares.
    assert fact is not None
    assert (fact.value, fact.unit, fact.period_end) == (
        Decimal("6.13"),
        "USD/share",
        date(2023, 9, 30),
    )


async def test_live_alphabet_fy2025_uses_revenue_tag_from_the_filing() -> None:
    from decimal import Decimal

    from api.db import build_engine, make_sessionmaker
    from api.repos.facts import SqlFactReader
    from common.config import get_settings

    engine = build_engine(get_settings().database_url)
    try:
        row = await SqlFactReader(make_sessionmaker(engine)).annual_fact(
            "0001652044-26-000018", "GOOGL", 2025, "revenue"
        )
    finally:
        await engine.dispose()
    assert row is not None
    assert (row.tag, row.value) == ("Revenues", Decimal("402836000000"))
