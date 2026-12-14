"""The risk comparison exposes original accessions and exact source passages."""

import httpx
import pytest
from fastapi import FastAPI

from api.deps import get_embedder_factory, get_section_reader
from api.repos.sections import AnnualRiskSection
from retrieval.embedder import FakeEmbedder

_PREVIOUS = AnnualRiskSection(
    "0000320193-24-000123",
    "item_1a",
    "Risk factors",
    "Item 1A. Risk factors",
    "https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm",
)
_CURRENT = AnnualRiskSection(
    "0000320193-25-000079",
    "item_1a",
    "Risk factors",
    "Item 1A. Risk factors\nMarket conditions remain uncertain.",
    "https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm",
)


class SectionFixture:
    async def annual_risk_sections(
        self, ticker: str, base_year: int, current_year: int
    ) -> tuple[AnnualRiskSection, AnnualRiskSection] | None:
        if (ticker, base_year, current_year) == ("AAPL", 2024, 2025):
            return _PREVIOUS, _CURRENT
        return None


@pytest.fixture(autouse=True)
def use_fake_risk_sources(app: FastAPI) -> None:
    app.dependency_overrides[get_section_reader] = SectionFixture
    app.dependency_overrides[get_embedder_factory] = lambda: FakeEmbedder


async def test_returns_exact_passages_and_filing_links(
    client: httpx.AsyncClient,
) -> None:
    response = await client.get(
        "/risk-factors?ticker=AAPL&base_year=2024&current_year=2025"
    )

    assert response.status_code == 200
    body = response.json()
    assert body["base_accession"] == _PREVIOUS.accession
    assert body["current_accession"] == _CURRENT.accession
    assert body["base_filing_url"] == _PREVIOUS.filing_url
    assert body["current_filing_url"] == _CURRENT.filing_url
    change = body["changes"][0]
    assert change["kind"] == "added"
    assert change["previous"] is None
    passage = change["current"]
    assert _CURRENT.text[passage["start"] : passage["end"]] == passage["text"]


@pytest.mark.parametrize(
    ("ticker", "base_year", "status"),
    [("AAPL", 2025, 422), ("TSLA", 2024, 404)],
)
async def test_rejects_invalid_comparisons(
    client: httpx.AsyncClient, ticker: str, base_year: int, status: int
) -> None:
    response = await client.get(
        "/risk-factors",
        params={"ticker": ticker, "base_year": base_year, "current_year": 2025},
    )

    assert response.status_code == status
