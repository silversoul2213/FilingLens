"""Filing sections expose the normalized text referenced by excerpts."""

import httpx
import pytest
from fastapi import FastAPI

from api.deps import get_section_reader
from api.repos.sections import FilingSection

_ACCESSION = "0000320193-23-000106"
_PATH = f"/filings/{_ACCESSION}/sections"


class SectionFixture:
    async def read(self, accession: str, section_key: str) -> FilingSection | None:
        if (accession, section_key) != (_ACCESSION, "item_8"):
            return None
        return FilingSection(
            accession, section_key, "Financial Statements", "📄 Revenue"
        )


@pytest.fixture(autouse=True)
def use_section_fixture(app: FastAPI) -> None:
    app.dependency_overrides[get_section_reader] = SectionFixture


async def test_section_returns_normalized_text(client: httpx.AsyncClient) -> None:
    response = await client.get(f"{_PATH}/item_8")

    assert response.status_code == 200
    assert response.json() == {
        "accession": _ACCESSION,
        "section_key": "item_8",
        "title": "Financial Statements",
        "text": "📄 Revenue",
    }


async def test_section_reports_absent_filing_section(client: httpx.AsyncClient) -> None:
    response = await client.get(f"{_PATH}/item_2")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
