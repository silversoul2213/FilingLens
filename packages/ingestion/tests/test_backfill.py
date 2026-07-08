"""Backfill CLI orchestration.

Unit tests are offline: a FakeEdgarClient replays the committed fixtures, so the
fetch → parse → (persist) wiring, the URL builders, the placeholder-User-Agent
guard, and arg parsing are all exercised with no network. One integration test
runs the full loop against the real schema via the savepoint db_session and
proves the backfill is idempotent.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ingestion.backfill import (
    backfill,
    companies_for_args,
    companyfacts_url,
    fetch_and_parse_company,
    parse_args,
    require_real_user_agent,
    submissions_url,
)
from ingestion.models import Filing, Section
from ingestion.universe import SPRINT_UNIVERSE, company_for

FIXTURES = Path(__file__).parent / "fixtures"
API = "https://data.sec.gov"
ARCHIVES = "https://www.sec.gov/Archives"


class FakeEdgarClient:
    """Replays committed fixtures by URL; records what was requested."""

    def __init__(self, responses: dict[str, str]) -> None:
        self._responses = responses
        self.requested: list[str] = []

    async def get_text(self, url: str) -> str:
        self.requested.append(url)
        return self._responses[url]


# The FY2023 10-K's primary-doc URL (built by discover_filings from the universe
# CIK + fixture accession). The FY2024 10-K's URL is deliberately absent from the
# fake, so section-loading for it hits the log-and-continue path.
_FY2023_DOC_URL = (
    "https://www.sec.gov/Archives/edgar/data/320193/"
    "000032019323000106/aapl-20230930.htm"
)


def _aapl_client() -> FakeEdgarClient:
    aapl = company_for("AAPL")
    return FakeEdgarClient(
        {
            submissions_url(API, aapl): (
                FIXTURES / "submissions_aapl.json"
            ).read_text(),
            companyfacts_url(API, aapl): (
                FIXTURES / "companyfacts_aapl.json"
            ).read_text(),
            _FY2023_DOC_URL: (FIXTURES / "aapl_10k_2023_excerpt.htm").read_text(),
        }
    )


def test_submissions_and_companyfacts_urls_use_padded_cik() -> None:
    aapl = company_for("AAPL")
    assert submissions_url(API, aapl) == (
        "https://data.sec.gov/submissions/CIK0000320193.json"
    )
    assert companyfacts_url(API, aapl) == (
        "https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"
    )


async def test_fetch_and_parse_company_returns_filings_and_facts() -> None:
    client = _aapl_client()

    filings, facts = await fetch_and_parse_company(
        client, company_for("AAPL"), api_base_url=API, archives_base_url=ARCHIVES
    )

    assert {f.accession_number for f in filings} == {
        "0000320193-24-000123",
        "0000320193-23-000106",
    }
    # AAPL FY2023 revenue is present among the parsed annual facts.
    tag = company_for("AAPL").revenue_tag
    fy2023 = {f.value for f in facts if f.tag == tag and f.fiscal_year == 2023}
    assert Decimal("383285000000") in fy2023
    # Both endpoints were fetched, exactly once each.
    assert len(client.requested) == 2


def test_require_real_user_agent_rejects_placeholder() -> None:
    with pytest.raises(RuntimeError):
        require_real_user_agent("FilingLens/0.1 (set EDGAR_USER_AGENT to a real email)")


def test_require_real_user_agent_accepts_real_contact() -> None:
    require_real_user_agent("FilingLens research analyst@example.com")  # no raise


def test_parse_args_all_selects_whole_universe() -> None:
    assert companies_for_args(parse_args(["--all"])) == SPRINT_UNIVERSE


def test_parse_args_ticker_selects_one_company() -> None:
    companies = companies_for_args(parse_args(["--ticker", "NVDA"]))
    assert [c.ticker for c in companies] == ["NVDA"]


def test_companies_for_unknown_ticker_raises() -> None:
    with pytest.raises(KeyError):
        companies_for_args(parse_args(["--ticker", "TSLA"]))


@pytest.mark.integration
async def test_backfill_persists_and_is_idempotent(db_session: AsyncSession) -> None:
    client = _aapl_client()
    aapl = (company_for("AAPL"),)

    first = await backfill(
        client, db_session, aapl, api_base_url=API, archives_base_url=ARCHIVES
    )
    second = await backfill(
        client, db_session, aapl, api_base_url=API, archives_base_url=ARCHIVES
    )

    first_filings, first_facts, first_sections = first["AAPL"]
    second_filings, second_facts, second_sections = second["AAPL"]
    assert first_filings == 2  # the two 10-Ks in the fixture
    assert first_facts > 0
    # Sections load only for the FY2023 10-K (its HTML is in the fake); the FY2024
    # 10-K's doc URL is absent, exercising the log-and-continue path.
    assert first_sections > 0
    # A re-run inserts nothing new (idempotent across filings, facts, and sections).
    assert second_filings == 0
    assert second_facts == 0
    assert second_sections == 0

    filing_count = await db_session.scalar(
        select(func.count()).select_from(Filing).where(Filing.ticker == "AAPL")
    )
    assert filing_count == 2
    section_count = await db_session.scalar(select(func.count()).select_from(Section))
    assert section_count == first_sections
