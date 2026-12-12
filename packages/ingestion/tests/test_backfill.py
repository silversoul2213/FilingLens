"""Backfill CLI orchestration.

Unit tests are offline: a FakeEdgarClient replays the committed fixtures, so the
fetch → parse → (persist) wiring, the URL builders, the placeholder-User-Agent
guard, and arg parsing are all exercised with no network. One integration test
runs the full loop against the real schema via the savepoint db_session and
proves the backfill is idempotent.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import delete, func, select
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
from ingestion.models import EMBEDDING_DIM, Chunk, Fact, Filing, Section
from ingestion.universe import SPRINT_UNIVERSE, company_for
from retrieval.embedder import FakeEmbedder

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


def _aapl_client(overrides: dict[str, str] | None = None) -> FakeEdgarClient:
    aapl = company_for("AAPL")
    responses = {
        submissions_url(API, aapl): (FIXTURES / "submissions_aapl.json").read_text(),
        companyfacts_url(API, aapl): (FIXTURES / "companyfacts_aapl.json").read_text(),
        _FY2023_DOC_URL: (FIXTURES / "aapl_10k_2023_excerpt.htm").read_text(),
    }
    responses.update(overrides or {})
    return FakeEdgarClient(responses)


async def _purge_aapl(session: AsyncSession) -> None:
    """Delete all AAPL-scoped rows WITHIN the caller's rolled-back savepoint.

    The shared dev DB may already hold AAPL's real history from a prior backfill,
    which would make the absolute-count assertions below (``== 2`` filings, etc.)
    fail. Clearing AAPL here — children before parents for the FKs — gives the
    test a clean slate without touching real data: the db_session fixture's outer
    rollback restores everything. This keeps the assertions strong (not weakened
    to tolerate leftovers) and hermetic in any environment.
    """
    aapl = company_for("AAPL")
    aapl_filing_ids = select(Filing.id).where(Filing.ticker == aapl.ticker)
    await session.execute(delete(Chunk).where(Chunk.filing_id.in_(aapl_filing_ids)))
    await session.execute(delete(Section).where(Section.filing_id.in_(aapl_filing_ids)))
    await session.execute(delete(Fact).where(Fact.cik == aapl.cik))
    await session.execute(delete(Filing).where(Filing.ticker == aapl.ticker))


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


async def test_since_fy_reads_relevant_archives_and_filters_by_report_year() -> None:
    aapl = company_for("AAPL")
    root = json.loads((FIXTURES / "submissions_aapl.json").read_text())
    columns = root["filings"]["recent"]
    shard = {key: [values[2], values[3]] for key, values in columns.items()}
    # The oldest report was filed a year later. Its report period controls scope.
    shard["reportDate"].append("2022-09-24")
    shard["filingDate"].append("2023-01-10")
    shard["accessionNumber"].append("0000320193-23-000001")
    shard["primaryDocument"].append("old.htm")
    shard["form"].append("10-K")
    root["filings"]["recent"] = {key: values[:3] for key, values in columns.items()}
    active_name = "CIK0000320193-submissions-001.json"
    root["filings"]["files"] = [
        {"name": active_name, "filingTo": "2024-11-01"},
        {"name": "CIK0000320193-submissions-002.json", "filingTo": "2022-12-31"},
    ]
    shard_url = f"{API}/submissions/{active_name}"
    client = _aapl_client(
        {
            submissions_url(API, aapl): json.dumps(root),
            shard_url: json.dumps(shard),
        }
    )
    filings, facts = await fetch_and_parse_company(
        client, aapl, api_base_url=API, archives_base_url=ARCHIVES, since_fy=2023
    )
    assert [f.accession_number for f in filings] == [
        "0000320193-24-000123",
        "0000320193-23-000106",
    ]
    assert facts
    assert {f.accession_number for f in facts} <= {f.accession_number for f in filings}
    assert client.requested.count(shard_url) == 1
    assert len(client.requested) == 3


def test_since_fy_cli_accepts_history_lower_bound() -> None:
    assert parse_args(["--ticker", "META", "--since-fy", "2023"]).since_fy == 2023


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


def test_parse_args_rebuild_sections_defaults_false_and_opts_in() -> None:
    assert parse_args(["--ticker", "NVDA"]).rebuild_sections is False
    assert (
        parse_args(["--ticker", "NVDA", "--rebuild-sections"]).rebuild_sections is True
    )


@pytest.mark.integration
async def test_backfill_rebuild_sections_reparses_and_rechunks(
    db_session: AsyncSession,
) -> None:
    client = _aapl_client()
    aapl = (company_for("AAPL"),)
    embedder = FakeEmbedder(EMBEDDING_DIM)
    await _purge_aapl(db_session)

    first = await backfill(
        client, db_session, aapl, embedder, api_base_url=API, archives_base_url=ARCHIVES
    )
    # A plain re-run is a no-op (idempotent)...
    plain = await backfill(
        client, db_session, aapl, embedder, api_base_url=API, archives_base_url=ARCHIVES
    )
    # ...but --rebuild-sections drops each filing's sections + chunks and re-parses.
    rebuilt = await backfill(
        client,
        db_session,
        aapl,
        embedder,
        api_base_url=API,
        archives_base_url=ARCHIVES,
        rebuild_sections=True,
    )

    _, _, first_sections, first_chunks = first["AAPL"]
    _, _, plain_sections, plain_chunks = plain["AAPL"]
    _, _, rebuilt_sections, rebuilt_chunks = rebuilt["AAPL"]
    assert first_sections > 0 and first_chunks > 0
    assert plain_sections == 0 and plain_chunks == 0  # nothing re-inserted
    assert rebuilt_sections == first_sections  # dropped, then re-parsed
    assert rebuilt_chunks == first_chunks

    # No duplication survives the rebuild — the drop happened before re-insert.
    aapl_ids = select(Filing.id).where(Filing.ticker == "AAPL")
    section_count = await db_session.scalar(
        select(func.count()).select_from(Section).where(Section.filing_id.in_(aapl_ids))
    )
    chunk_count = await db_session.scalar(
        select(func.count()).select_from(Chunk).where(Chunk.filing_id.in_(aapl_ids))
    )
    assert section_count == first_sections
    assert chunk_count == first_chunks


@pytest.mark.integration
async def test_rebuild_sections_survives_a_failed_reparse(
    db_session: AsyncSession,
) -> None:
    # The data-loss edge of a rebuild: if the re-parse FAILS (doc now yields no
    # Item sections), the filing's previously good sections must survive — the
    # delete must happen inside the filing's savepoint AFTER a successful parse,
    # or a --rebuild-sections run would commit the deletion and silently erase
    # the filing from the index.
    client = _aapl_client()
    aapl = (company_for("AAPL"),)
    embedder = FakeEmbedder(EMBEDDING_DIM)
    await _purge_aapl(db_session)

    first = await backfill(
        client, db_session, aapl, embedder, api_base_url=API, archives_base_url=ARCHIVES
    )
    _, _, first_sections, first_chunks = first["AAPL"]
    assert first_sections > 0 and first_chunks > 0

    broken = _aapl_client(
        {_FY2023_DOC_URL: "<html><body><p>no items here</p></body></html>"}
    )
    rebuilt = await backfill(
        broken,
        db_session,
        aapl,
        embedder,
        api_base_url=API,
        archives_base_url=ARCHIVES,
        rebuild_sections=True,
    )

    _, _, rebuilt_sections, _ = rebuilt["AAPL"]
    assert rebuilt_sections == 0  # the failed filing rolled back, none re-persisted

    aapl_ids = select(Filing.id).where(Filing.ticker == "AAPL")
    section_count = await db_session.scalar(
        select(func.count()).select_from(Section).where(Section.filing_id.in_(aapl_ids))
    )
    chunk_count = await db_session.scalar(
        select(func.count()).select_from(Chunk).where(Chunk.filing_id.in_(aapl_ids))
    )
    assert section_count == first_sections  # pre-existing sections survived
    assert chunk_count == first_chunks  # and their chunks


@pytest.mark.integration
async def test_backfill_persists_and_is_idempotent(db_session: AsyncSession) -> None:
    client = _aapl_client()
    aapl = (company_for("AAPL"),)
    embedder = FakeEmbedder(EMBEDDING_DIM)
    await _purge_aapl(db_session)  # clean slate within the rolled-back savepoint

    first = await backfill(
        client,
        db_session,
        aapl,
        embedder,
        api_base_url=API,
        archives_base_url=ARCHIVES,
    )
    second = await backfill(
        client,
        db_session,
        aapl,
        embedder,
        api_base_url=API,
        archives_base_url=ARCHIVES,
    )

    first_filings, first_facts, first_sections, first_chunks = first["AAPL"]
    second_filings, second_facts, second_sections, second_chunks = second["AAPL"]
    assert first_filings == 2  # the two 10-Ks in the fixture
    assert first_facts > 0
    # Sections load only for the FY2023 10-K (its HTML is in the fake); the FY2024
    # 10-K's doc URL is absent, exercising the log-and-continue path.
    assert first_sections > 0
    assert first_chunks > 0  # chunks built + embedded from the loaded sections
    # A re-run inserts nothing new (idempotent across filings, facts, sections, chunks).
    assert second_filings == 0
    assert second_facts == 0
    assert second_sections == 0
    assert second_chunks == 0

    filing_count = await db_session.scalar(
        select(func.count()).select_from(Filing).where(Filing.ticker == "AAPL")
    )
    assert filing_count == 2
    aapl_filing_ids = select(Filing.id).where(Filing.ticker == "AAPL")
    section_count = await db_session.scalar(
        select(func.count())
        .select_from(Section)
        .where(Section.filing_id.in_(aapl_filing_ids))
    )
    assert section_count == first_sections
    chunk_count = await db_session.scalar(
        select(func.count())
        .select_from(Chunk)
        .where(Chunk.filing_id.in_(aapl_filing_ids))
    )
    assert chunk_count == first_chunks
