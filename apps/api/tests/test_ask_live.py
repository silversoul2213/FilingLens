"""Live /ask pipeline smoke: REAL retrieval (bge embedder + DbHybridSearcher +
cross-encoder over the backfilled corpus) through the AnswerService, with the
grounded-extractive fake model — zero Anthropic calls.

This is the /ask-level regression guard for NVDA's item_15 financials: if the
index loses the statements, retrieval stops surfacing 215,938 and the grounded
model can no longer echo it. Run explicitly after `make backfill`:

    uv run --group models pytest apps/api/tests/test_ask_live.py -m live -s
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from agents.testing import GroundedExtractiveAnswerModel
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
