"""Backfill CLI — ingest the pinned universe from live EDGAR into Postgres.

``python -m ingestion.backfill --all`` (or ``--ticker AAPL``). All sec.gov traffic
goes through the rate-limited ``EdgarClient`` (a real User-Agent is required — the
run refuses to start while it's still the placeholder). Per company: submissions +
XBRL facts are parsed and persisted, then each 10-K's HTML is fetched and its
sections parsed and persisted. Everything is idempotent (ON CONFLICT DO NOTHING),
so re-running is safe; a section-parse failure on one filing is logged and skipped
(thin scope — spot-check, don't chase accuracy).

``_amain`` / ``main`` are thin live glue (construct the real client + engine) over
the tested orchestration in ``backfill`` / ``fetch_and_parse_company``; they are
not unit-tested because doing so would only exercise mocked I/O.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence
from typing import Protocol

import httpx
import structlog
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from common.config import get_settings
from ingestion.client import EdgarClient, FileCache
from ingestion.parser import parse_sections
from ingestion.persistence import (
    filing_ids_by_accession,
    persist_facts,
    persist_filings,
    persist_sections,
)
from ingestion.submissions import ParsedFiling, discover_filings
from ingestion.universe import SPRINT_UNIVERSE, Company, company_for
from ingestion.xbrl import ParsedFact, parse_company_facts

_UA_PLACEHOLDER_MARKER = "set EDGAR_USER_AGENT"
_log = structlog.get_logger(__name__)


class TextFetcher(Protocol):
    """The slice of ``EdgarClient`` the backfill needs — a URL → text fetch."""

    async def get_text(self, url: str) -> str: ...


def submissions_url(api_base_url: str, company: Company) -> str:
    return f"{api_base_url}/submissions/CIK{company.cik}.json"


def companyfacts_url(api_base_url: str, company: Company) -> str:
    return f"{api_base_url}/api/xbrl/companyfacts/CIK{company.cik}.json"


async def fetch_and_parse_company(
    fetcher: TextFetcher,
    company: Company,
    *,
    api_base_url: str,
    archives_base_url: str,
) -> tuple[list[ParsedFiling], list[ParsedFact]]:
    """Fetch a company's submissions + companyfacts and parse both."""
    submissions = await fetcher.get_text(submissions_url(api_base_url, company))
    filings = discover_filings(
        company, submissions, archives_base_url=archives_base_url
    )
    companyfacts = await fetcher.get_text(companyfacts_url(api_base_url, company))
    facts = parse_company_facts(company, companyfacts)
    return filings, facts


async def _load_sections(
    fetcher: TextFetcher, session: AsyncSession, filings: Sequence[ParsedFiling]
) -> int:
    """Fetch each filing's HTML, parse its sections, and persist them."""
    ids = await filing_ids_by_accession(session, [f.accession_number for f in filings])
    total = 0
    for filing in filings:
        filing_id = ids.get(filing.accession_number)
        if filing_id is None:
            continue
        try:
            html = await fetcher.get_text(filing.primary_doc_url)
            sections = parse_sections(html)
        except (ValueError, KeyError) as exc:  # parse failed / doc missing
            _log.warning(
                "section_parse_failed",
                accession=filing.accession_number,
                error=str(exc),
            )
            continue
        total += await persist_sections(session, filing_id, sections)
    return total


async def backfill(
    fetcher: TextFetcher,
    session: AsyncSession,
    companies: Sequence[Company],
    *,
    api_base_url: str,
    archives_base_url: str,
) -> dict[str, tuple[int, int, int]]:
    """Fetch/parse/persist each company; return (filings, facts, sections) counts."""
    results: dict[str, tuple[int, int, int]] = {}
    for company in companies:
        filings, facts = await fetch_and_parse_company(
            fetcher,
            company,
            api_base_url=api_base_url,
            archives_base_url=archives_base_url,
        )
        n_filings = await persist_filings(session, filings)
        n_facts = await persist_facts(session, facts)
        n_sections = await _load_sections(fetcher, session, filings)
        await session.commit()
        results[company.ticker] = (n_filings, n_facts, n_sections)
    return results


def require_real_user_agent(user_agent: str) -> None:
    """Refuse a live run while the User-Agent is still the config placeholder."""
    if _UA_PLACEHOLDER_MARKER in user_agent:
        raise RuntimeError(
            "Set EDGAR_USER_AGENT to a real 'AppName contact@email' in .env before a "
            "live backfill — SEC 403-blocks generic/missing User-Agents."
        )


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="ingestion.backfill")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="ingest the whole universe")
    group.add_argument("--ticker", help="ingest a single ticker, e.g. AAPL")
    return parser.parse_args(argv)


def companies_for_args(args: argparse.Namespace) -> tuple[Company, ...]:
    if args.all:
        return SPRINT_UNIVERSE
    return (company_for(args.ticker),)


async def _amain(argv: Sequence[str]) -> None:
    args = parse_args(argv)
    settings = get_settings()
    require_real_user_agent(settings.edgar_user_agent)
    companies = companies_for_args(args)

    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    cache = FileCache(settings.edgar_cache_dir)
    try:
        async with httpx.AsyncClient(timeout=30) as http:
            client = EdgarClient(
                http,
                user_agent=settings.edgar_user_agent,
                cache=cache,
                max_rps=settings.edgar_max_rps,
            )
            sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
            async with sessionmaker() as session:
                results = await backfill(
                    client,
                    session,
                    companies,
                    api_base_url=settings.edgar_api_base_url,
                    archives_base_url=settings.edgar_archives_base_url,
                )
    finally:
        await engine.dispose()

    for ticker, (n_filings, n_facts, n_sections) in results.items():
        print(
            f"{ticker}: +{n_filings} filings, +{n_facts} facts, +{n_sections} sections"
        )


def main() -> None:
    asyncio.run(_amain(sys.argv[1:]))


if __name__ == "__main__":
    main()
