"""Annual comparison requests calculate with two verified sources and no model."""

from datetime import date
from decimal import Decimal

import httpx
import pytest
from fastapi import FastAPI

from agents.answer_types import FactEvidence
from agents.table import FiscalPeriod
from api.deps import get_answer_model, get_fact_reader, get_retriever
from common.config import Settings
from common.retrieval_types import Chunk, RetrievedChunk, SearchFilters

_QUESTION = "By how much did Apple's revenue change from FY2023 to FY2024?"
_REVENUE = {
    2023: ("0000320193-23-000106", "383,285", date(2023, 9, 30)),
    2024: ("0000320193-24-000123", "391,035", date(2024, 9, 28)),
}


class NoModel:
    async def generate(self, *, system: str, user: str) -> None:
        raise AssertionError("Annual comparisons must not use the model")


class EvidenceRetriever:
    def __init__(self, omit: int | None = None) -> None:
        self.omit = omit

    async def retrieve(
        self, query: str, filters: SearchFilters, k: int
    ) -> list[RetrievedChunk]:
        year = filters.fiscal_year
        assert year in (2023, 2024)
        assert filters.ticker == "AAPL"
        assert filters.form_type == "10-K"
        if year == self.omit:
            return []
        filing, amount, _ = _REVENUE[year]
        quote = f"Revenue was ${amount} million."
        return [
            RetrievedChunk(
                Chunk(
                    f"{filing}:item_8:0",
                    filing,
                    "AAPL",
                    "0000320193",
                    "10-K",
                    year,
                    "item_8",
                    0,
                    quote,
                    0,
                    len(quote),
                    5,
                ),
                1.0,
            )
        ]


class ReportedFacts:
    async def reported_fact(
        self,
        accession: str,
        ticker: str,
        fiscal_year: int,
        fiscal_period: FiscalPeriod,
        metric: str,
    ) -> FactEvidence | None:
        filing, amount, end_date = _REVENUE[fiscal_year]
        if (accession, ticker, metric, fiscal_period) != (
            filing,
            "AAPL",
            "revenue",
            "FY",
        ):
            return None
        return FactEvidence(
            "us-gaap",
            "Revenues",
            "USD",
            Decimal(amount.replace(",", "")) * 1_000_000,
            end_date,
        )


@pytest.fixture(autouse=True)
def use_comparison_fixtures(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "api.deps.get_settings",
        lambda: Settings(_env_file=None, database_url="postgresql://test@localhost/db"),
    )
    app.dependency_overrides[get_answer_model] = NoModel
    app.dependency_overrides[get_fact_reader] = ReportedFacts
    app.dependency_overrides[get_retriever] = EvidenceRetriever


async def test_annual_comparison_returns_signed_decimal_with_both_citations(
    client: httpx.AsyncClient,
) -> None:
    response = await client.post("/ask", json={"question": _QUESTION})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert "$7,750,000,000" in body["answer"]
    assert body["meta"]["model"] is None
    assert body["meta"]["cost_usd"] == "0"
    assert body["claims"][0]["citation_indexes"] == [0, 1]
    accessions = [filing for filing, _, _ in _REVENUE.values()]
    assert [citation["accession"] for citation in body["citations"]] == accessions
    assert body["calculation"]["value"] == "7750000000"
    assert [entry["accession"] for entry in body["calculation"]["inputs"]] == accessions


async def test_comparison_abstains_without_evidence_for_both_periods(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    app.dependency_overrides[get_retriever] = lambda: EvidenceRetriever(omit=2023)
    response = await client.post("/ask", json={"question": _QUESTION})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "abstained"
    assert body["calculation"] is None
    assert body["meta"]["cost_usd"] == "0"
