"""Offline e2e over the verbatim fixture corpus: full HTTP flow through the
real pipeline classes — InMemoryHybridSearcher fusion, the real
CrossEncoderReranker with a deterministic token-overlap scorer, the real
run_in_threadpool offload, and the grounded-extractive model that can only
echo figures retrieval actually surfaced.

Assertions key on accession + figure-in-quote (never chunk_index) so a future
re-chunking cannot silently invalidate them; the fixture README carries per-row
provenance.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from contextlib import nullcontext
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from agents.answer_types import FactEvidence
from agents.prompting import load_prompt, prompt_hash
from agents.testing import GroundedExtractiveAnswerModel, ScriptedAnswerModel
from api.deps import (
    get_answer_model,
    get_answer_service,
    get_fact_reader,
    get_retriever,
)
from api.repos.retrieval import ThreadpoolRetriever, build_sync_pipeline
from api.services.ask import AnswerService
from common.retrieval_types import Chunk
from retrieval.embedder import FakeEmbedder
from retrieval.reranker import CrossEncoderReranker
from retrieval.search import InMemoryHybridSearcher

_FIXTURE = Path(__file__).parent / "fixtures" / "ask_chunks.jsonl"

AAPL_ACCESSION = "0000320193-23-000106"
NVDA_ACCESSION = "0001045810-26-000021"


def _load_rows() -> list[dict[str, Any]]:
    with _FIXTURE.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def _load_chunks() -> list[Chunk]:
    return [Chunk(**row) for row in _load_rows()]


def _token_overlap_scorer(query: str, text: str) -> float:
    """Deterministic reranker scorer: share of query tokens present in the text."""
    query_tokens = set(re.findall(r"[a-z0-9]+", query.lower()))
    text_tokens = set(re.findall(r"[a-z0-9]+", text.lower()))
    if not query_tokens:
        return 0.0
    return len(query_tokens & text_tokens) / len(query_tokens)


@pytest.fixture
def e2e_client(app: FastAPI, client: httpx.AsyncClient) -> Iterator[httpx.AsyncClient]:
    chunks = _load_chunks()
    searcher = InMemoryHybridSearcher(chunks, FakeEmbedder(dimension=64))
    reranker = CrossEncoderReranker(_token_overlap_scorer)
    pipeline = build_sync_pipeline(
        # The in-memory searcher needs no DB; a null session keeps the real
        # session-lifecycle code path in play.
        lambda: nullcontext(cast("Session", object())),
        make_searcher=lambda session: searcher,
        get_reranker=lambda: reranker,
        candidate_k=50,
    )
    service = AnswerService(
        ThreadpoolRetriever(pipeline),
        GroundedExtractiveAnswerModel(),
        top_k=8,
        max_context_chunks=8,
    )
    app.dependency_overrides[get_answer_service] = lambda: service
    yield client


async def test_aapl_fy2023_revenue_is_answered_with_a_citation_into_the_right_filing(
    e2e_client: httpx.AsyncClient,
) -> None:
    resp = await e2e_client.post(
        "/ask",
        json={
            "question": "What was Apple's total net sales in fiscal 2023?",
            "filters": {"ticker": "AAPL", "fiscal_year": 2023},
        },
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "answered"
    assert "383,285" in body["answer"]

    cited = [c for c in body["citations"] if "383,285" in c["quote"]]
    assert cited, "the figure must be backed by a citation whose quote carries it"
    citation = cited[0]
    assert citation["accession"] == AAPL_ACCESSION
    assert citation["ticker"] == "AAPL"
    assert citation["fiscal_year"] == 2023

    # Span consistency, derived from the fixture (not implementation output):
    # the quote is the fixture chunk verbatim and the span length matches it.
    fixture_texts = {row["chunk_id"]: row["text"] for row in _load_rows()}
    assert citation["quote"] == fixture_texts[citation["chunk_id"]]
    assert citation["char_end"] - citation["char_start"] == len(citation["quote"])

    # Every claim maps to at least one valid citation index.
    for claim in body["claims"]:
        assert claim["citation_indexes"]
        assert all(0 <= i < len(body["citations"]) for i in claim["citation_indexes"])


async def test_nvda_fy2026_revenue_cites_item_15_financials(
    e2e_client: httpx.AsyncClient,
) -> None:
    # Regression guard: NVDA's financial statements live under item_15 (item_8
    # is a cross-reference pointer, present in the corpus as a distractor).
    resp = await e2e_client.post(
        "/ask",
        json={
            "question": "What was NVIDIA's total revenue in fiscal year 2026?",
            "filters": {"ticker": "NVDA", "fiscal_year": 2026},
        },
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "answered"
    assert "215,938" in body["answer"]

    cited = [c for c in body["citations"] if "215,938" in c["quote"]]
    assert cited, "the figure must be backed by a citation whose quote carries it"
    citation = cited[0]
    assert citation["accession"] == NVDA_ACCESSION
    assert citation["section_key"] == "item_15"


async def test_question_with_filters_matching_no_chunks_abstains(
    e2e_client: httpx.AsyncClient,
) -> None:
    resp = await e2e_client.post(
        "/ask",
        json={
            "question": "What was Apple's total net sales in fiscal 1999?",
            "filters": {"ticker": "AAPL", "fiscal_year": 1999},
        },
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "abstained"
    assert body["abstain_reason"] == "no_chunks"
    assert body["citations"] == []


async def test_retrieved_but_unsupported_question_abstains_via_sentinel(
    e2e_client: httpx.AsyncClient,
) -> None:
    # Risk-factor text is retrieved (the filters match a figure-free chunk) but
    # holds no evidence — the model-side sentinel path, distinct from no_chunks.
    resp = await e2e_client.post(
        "/ask",
        json={
            "question": "What was Apple's total net sales in fiscal 2023?",
            "filters": {"ticker": "AAPL", "section_key": "item_1a"},
        },
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "abstained"
    assert body["abstain_reason"] == "insufficient_evidence"


class FixtureFactReader:
    async def annual_fact(
        self, accession: str, ticker: str, fiscal_year: int, metric: str
    ) -> FactEvidence | None:
        if (accession, ticker, fiscal_year, metric) != (
            NVDA_ACCESSION,
            "NVDA",
            2026,
            "revenue",
        ):
            return None
        return FactEvidence(
            "us-gaap", "Revenues", "USD", Decimal("2.1593800E+11"), date(2026, 1, 25)
        )


@pytest.mark.parametrize(
    ("amount", "scale", "ticker", "year", "metric", "status"),
    [
        ("215,938", "million", "NVDA", 2026, "revenue", "answered"),
        ("215,939", "million", "NVDA", 2026, "revenue", "abstained"),
        ("22,459", "million", "NVDA", 2026, "revenue", "abstained"),
        ("215,938", "billion", "NVDA", 2026, "revenue", "abstained"),
        ("215,938", "million", "AAPL", 2026, "revenue", "abstained"),
        ("215,938", "million", "NVDA", 2025, "revenue", "abstained"),
        ("215,938", "million", "NVDA", 2026, "operating income", "abstained"),
    ],
)
async def test_http_answer_is_checked_against_cited_filing_and_xbrl(
    app: FastAPI,
    client: httpx.AsyncClient,
    amount: str,
    scale: str,
    ticker: str,
    year: int,
    metric: str,
    status: str,
) -> None:
    chunks = _load_chunks()
    chunk = next(
        chunk
        for chunk in chunks
        if chunk.filing_accession == NVDA_ACCESSION and "215,938" in chunk.text
    )
    searcher = InMemoryHybridSearcher(chunks, FakeEmbedder(dimension=64))
    pipeline = build_sync_pipeline(
        lambda: nullcontext(cast("Session", object())),
        make_searcher=lambda session: searcher,
        get_reranker=lambda: CrossEncoderReranker(_token_overlap_scorer),
        candidate_k=50,
    )
    model = ScriptedAnswerModel(
        f"{ticker} {metric} in FY{year} was ${amount} {scale}. [{chunk.chunk_id}]"
    )
    app.dependency_overrides[get_retriever] = lambda: ThreadpoolRetriever(pipeline)
    app.dependency_overrides[get_answer_model] = lambda: model
    app.dependency_overrides[get_fact_reader] = FixtureFactReader
    response = await client.post(
        "/ask",
        json={
            "question": "What was NVIDIA's total revenue in fiscal year 2026?",
            "filters": {"ticker": "NVDA", "fiscal_year": 2026},
        },
    )

    assert response.status_code == 200
    assert response.headers["x-filinglens-prompt-hash"] == prompt_hash(
        load_prompt("answer_v2")
    )
    body = response.json()
    assert body["status"] == status
    if status == "answered":
        (claim,) = body["claims"]
        assert claim["fact"] == {
            "taxonomy": "us-gaap",
            "tag": "Revenues",
            "unit": "USD",
            "value": "215938000000",
            "period_end": "2026-01-25",
        }
        assert body["citations"][0]["section_key"] == "item_15"
    else:
        assert body["answer"] is None
        assert body["citations"] == []
        assert body["abstain_reason"] == "verification_failed"


@pytest.mark.parametrize(
    ("question", "tail", "expected_status"),
    [
        ("NVIDIA FY 2026 consolidated revenue?", "", "answered"),
        ("What net income did Nvidia report in FY2026?", "", "abstained"),
        ("What was Broadcom's annual revenue for FY2026?", "", "abstained"),
        ("What was NVIDIA's quarterly revenue in fiscal 2026?", "", "abstained"),
        ("What was NVIDIA's Gaming revenue in fiscal 2026?", "", "abstained"),
        ("What was NVIDIA's total revenue in fiscal 2025?", "", "abstained"),
        (
            "NVIDIA FY 2026 consolidated revenue?",
            " It was forecast to double next year.",
            "abstained",
        ),
        (
            "NVIDIA FY 2026 consolidated revenue?",
            " Cash flow also doubled. [0000000000-00-000000:item_7:0]",
            "abstained",
        ),
    ],
)
async def test_ask_rejects_claims_outside_the_requested_scope(
    app: FastAPI,
    client: httpx.AsyncClient,
    question: str,
    tail: str,
    expected_status: str,
) -> None:
    chunks = _load_chunks()
    target = next(
        chunk
        for chunk in chunks
        if chunk.filing_accession == NVDA_ACCESSION and "215,938" in chunk.text
    )
    searcher = InMemoryHybridSearcher(chunks, FakeEmbedder(dimension=64))
    pipeline = build_sync_pipeline(
        lambda: nullcontext(cast("Session", object())),
        make_searcher=lambda session: searcher,
        get_reranker=lambda: CrossEncoderReranker(_token_overlap_scorer),
        candidate_k=50,
    )
    model = ScriptedAnswerModel(
        f"NVDA revenue in FY2026 was $215,938 million. [{target.chunk_id}]{tail}"
    )
    app.dependency_overrides[get_retriever] = lambda: ThreadpoolRetriever(pipeline)
    app.dependency_overrides[get_answer_model] = lambda: model
    app.dependency_overrides[get_fact_reader] = FixtureFactReader
    result = await client.post("/ask", json={"question": question})

    assert result.status_code == 200
    assert result.json()["status"] == expected_status
