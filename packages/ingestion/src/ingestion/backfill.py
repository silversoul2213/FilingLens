"""Backfill CLI — ingest the pinned universe from live EDGAR into Postgres.

``python -m ingestion.backfill --all`` (or ``--ticker AAPL``). All sec.gov traffic
goes through the rate-limited ``EdgarClient`` (a real User-Agent is required — the
run refuses to start while it's still the placeholder). Per company: submissions +
XBRL facts are parsed and persisted, then each selected filing's HTML is fetched and its
sections parsed and persisted, then each section is chunked, embedded, and its
chunks persisted. Everything is idempotent (ON CONFLICT DO NOTHING), so re-running
is safe; a section-parse failure on one filing is logged and skipped (thin scope —
spot-check, don't chase accuracy). ``--rebuild-chunks`` drops each filing's chunks
first, to re-embed with a new model without mixing vectors in the index.

``_amain`` / ``main`` are thin live glue (construct the real client, engine, and
bge embedder) over the tested orchestration in ``backfill`` / ``_load_chunks``;
they are not unit-tested because doing so would only exercise mocked I/O.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from datetime import date
from typing import Protocol

import httpx
import structlog
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from common.config import get_settings
from common.retrieval_types import Chunk, Embedder
from ingestion.client import EdgarClient, FileCache
from ingestion.parser import parse_sections
from ingestion.persistence import (
    chunk_ids_for_filing,
    delete_chunks_for_filing,
    delete_sections_for_filing,
    filing_ids_by_accession,
    filings_with_sections,
    persist_amendments,
    persist_chunks,
    persist_facts,
    persist_filings,
    persist_sections,
    sections_for_filing,
)
from ingestion.submissions import (
    ParsedAmendment,
    ParsedFiling,
    discover_filings,
    submission_archives,
)
from ingestion.universe import PHASE_ONE_UNIVERSE, SPRINT_UNIVERSE, Company, company_for
from ingestion.xbrl import (
    ParsedFact,
    parse_annual_facts,
    parse_quarter_facts,
    quarter_contexts,
    read_concepts,
)
from retrieval.bge import BgeEmbedder
from retrieval.chunker import chunk_section

_UA_PLACEHOLDER_MARKER = "set EDGAR_USER_AGENT"
_log = structlog.get_logger(__name__)

# (filings, facts, sections, chunks) inserted per company.
BackfillCounts = tuple[int, int, int, int]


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
    since_fy: int | None = None,
    through_fy: int | None = None,
    form_type: str = "10-K",
    amendments: dict[str, ParsedAmendment] | None = None,
) -> tuple[list[ParsedFiling], list[ParsedFact]]:
    """Fetch a company's submissions + companyfacts and parse both."""
    if form_type not in {"10-K", "10-Q"}:
        raise ValueError(f"Unsupported filing form: {form_type}")
    submissions = await fetcher.get_text(submissions_url(api_base_url, company))
    root = json.loads(submissions)
    if (
        not isinstance(root, dict)
        or str(root.get("cik")).zfill(10) != company.cik
        or "filings" not in root
    ):
        raise ValueError(f"Unexpected SEC submissions for {company.ticker}")
    companyfacts = await fetcher.get_text(companyfacts_url(api_base_url, company))
    concepts = read_concepts(companyfacts, expected_cik=company.cik)
    quarters = quarter_contexts(company, concepts) if form_type == "10-Q" else None
    pages = [submissions]
    if since_fy is not None:
        earliest = since_fy if quarters is None else since_fy - 1
        for name in submission_archives(company, submissions, earliest):
            pages.append(await fetcher.get_text(f"{api_base_url}/submissions/{name}"))
    by_accession: dict[str, ParsedFiling] = {}
    for page in pages:
        for filing in discover_filings(
            company,
            page,
            archives_base_url=archives_base_url,
            since_fy=since_fy,
            through_fy=through_fy,
            quarters=quarters,
            amendments=amendments,
        ):
            by_accession.setdefault(filing.accession_number, filing)
    if quarters is not None:
        contexts = {}
        for filing in by_accession.values():
            key = (filing.accession_number, filing.period_end_date.isoformat())
            contexts[key] = quarters[key]
        return list(by_accession.values()), parse_quarter_facts(
            company, concepts, contexts
        )
    facts = parse_annual_facts(company, concepts)
    if since_fy is not None or through_fy is not None:
        facts = [fact for fact in facts if fact.accession_number in by_accession]
    return list(by_accession.values()), facts


async def _load_sections(
    fetcher: TextFetcher,
    session: AsyncSession,
    filings: Sequence[ParsedFiling],
    *,
    rebuild: bool = False,
) -> int:
    """Fetch each filing's HTML, parse its sections, and persist them.

    Each filing loads inside its own savepoint, so a parse failure, a missing doc,
    or a fail-closed duplicate-key rejection rolls back just that filing and the
    rest still load — no half-written filing. On ``rebuild`` the filing's old
    chunks + sections are deleted inside that same savepoint, and only AFTER its
    HTML re-parsed successfully — a failed re-parse must roll back to the
    filing's previous sections, never commit a bare deletion.
    """
    ids = await filing_ids_by_accession(session, [f.accession_number for f in filings])
    # Replacing a layout requires an explicit rebuild. Mixing section keys from
    # different parser versions can produce overlapping spans in one filing.
    existing = (
        set() if rebuild else await filings_with_sections(session, list(ids.values()))
    )
    total = 0
    for filing in filings:
        filing_id = ids.get(filing.accession_number)
        if filing_id is None or filing_id in existing:
            continue
        try:
            async with session.begin_nested():
                html = await fetcher.get_text(filing.primary_doc_url)
                sections = parse_sections(html, form_type=filing.form_type)
                if rebuild:  # parse succeeded — now it is safe to drop the old rows
                    await delete_chunks_for_filing(session, filing_id)
                    await delete_sections_for_filing(session, filing_id)
                inserted = await persist_sections(session, filing_id, sections)
        except (ValueError, KeyError) as exc:  # parse failed / doc missing / dup key
            _log.warning(
                "section_load_failed",
                accession=filing.accession_number,
                error=str(exc),
            )
            continue
        total += inserted
    return total


async def _load_chunks(
    session: AsyncSession,
    filings: Sequence[ParsedFiling],
    embedder: Embedder,
    *,
    rebuild: bool = False,
) -> int:
    """Chunk each filing's persisted sections, embed, and persist the chunks.

    A chunk is sliced from a SECTION's own normalized text, so its offsets are
    section-relative (contract §6). Without ``rebuild`` an existing chunk_id is
    left untouched (persist_chunks is ON CONFLICT DO NOTHING) — fine while filings
    are immutable; a re-embed (new model or changed section text) must pass
    ``rebuild=True`` so the filing's chunks are dropped first and never leave two
    embedders' vectors mixed in one index.
    """
    ids = await filing_ids_by_accession(session, [f.accession_number for f in filings])
    total = 0
    for filing in filings:
        filing_id = ids.get(filing.accession_number)
        if filing_id is None:
            continue
        existing: set[str] = set()
        if rebuild:
            await delete_chunks_for_filing(session, filing_id)
        else:
            existing = await chunk_ids_for_filing(session, filing_id)
        pending: list[tuple[int, Chunk]] = []  # (section_id, chunk)
        for section in await sections_for_filing(session, filing_id):
            for chunk in chunk_section(
                text=section.text,
                filing_accession=filing.accession_number,
                ticker=filing.ticker,
                cik=filing.cik,
                form_type=filing.form_type,
                fiscal_year=filing.fiscal_year,
                section_key=section.section_key,
            ):
                if chunk.chunk_id not in existing:
                    pending.append((section.id, chunk))
        if not pending:
            continue
        vectors = embedder.embed_documents([c.text for _, c in pending])
        rows = [
            {
                "chunk_id": c.chunk_id,
                "filing_id": filing_id,
                "section_id": section_id,
                "filing_accession": c.filing_accession,
                "ticker": c.ticker,
                "cik": c.cik,
                "form_type": c.form_type,
                "fiscal_year": c.fiscal_year,
                "section_key": c.section_key,
                "chunk_index": c.chunk_index,
                "text": c.text,
                "char_start": c.char_start,
                "char_end": c.char_end,
                "token_count": c.token_count,
                "embedding": vec,
            }
            for (section_id, c), vec in zip(pending, vectors, strict=True)
        ]
        total += await persist_chunks(session, rows)
    return total


async def backfill(
    fetcher: TextFetcher,
    session: AsyncSession,
    companies: Sequence[Company],
    embedder: Embedder,
    *,
    api_base_url: str,
    archives_base_url: str,
    rebuild_chunks: bool = False,
    rebuild_sections: bool = False,
    since_fy: int | None = None,
    through_fy: int | None = None,
    form_type: str = "10-K",
    refresh_feeds: Callable[[], AbstractContextManager[TextFetcher]] | None = None,
) -> dict[str, BackfillCounts]:
    """Fetch/parse/persist each company; return (filings, facts, sections, chunks).

    ``rebuild_sections`` re-parses each filing's HTML (via ``fetcher`` — the EDGAR
    cache when the docs were fetched before, a sanctioned live fetch on a miss),
    replaces its sections, and re-embeds; the delete happens only after that
    filing's parse succeeded, inside its savepoint. It implies a chunk rebuild
    (the section text changed) — the path to repair a stale/partial sectioning.
    """
    results: dict[str, BackfillCounts] = {}
    for company in companies:
        amendments: dict[str, ParsedAmendment] = {}
        with refresh_feeds() if refresh_feeds else nullcontext(fetcher) as feeds:
            filings, facts = await fetch_and_parse_company(
                feeds,
                company,
                api_base_url=api_base_url,
                archives_base_url=archives_base_url,
                since_fy=since_fy,
                through_fy=through_fy,
                form_type=form_type,
                amendments=amendments,
            )
            recorded = await persist_amendments(session, list(amendments.values()))
            n_filings = await persist_filings(session, filings)
            n_facts = await persist_facts(session, facts)
            n_sections = await _load_sections(
                fetcher, session, filings, rebuild=rebuild_sections
            )
            n_chunks = await _load_chunks(
                session, filings, embedder, rebuild=rebuild_chunks or rebuild_sections
            )
            await session.commit()
        _log.info(
            "filing_amendments",
            ticker=company.ticker,
            observed=len(amendments),
            inserted=recorded,
        )
        results[company.ticker] = (n_filings, n_facts, n_sections, n_chunks)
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
    group.add_argument(
        "--universe",
        choices=("sprint", "phase1"),
        help="ingest the 5-issuer sprint or original 25-issuer universe",
    )
    group.add_argument("--ticker", help="ingest a single ticker, e.g. AAPL")
    parser.add_argument(
        "--rebuild-chunks",
        action="store_true",
        help="drop each filing's chunks first, then re-embed (no vector mixing)",
    )
    parser.add_argument(
        "--rebuild-sections",
        action="store_true",
        help="drop each filing's sections + chunks first, then re-parse from the "
        "EDGAR cache and re-embed (repairs a stale/partial sectioning)",
    )
    parser.add_argument(
        "--since-fy",
        type=int,
        help="search SEC archives for filings from this fiscal year onward",
    )
    parser.add_argument(
        "--refresh-feeds",
        action="store_true",
        help="refresh SEC JSON feeds while reusing cached filing documents",
    )
    parser.add_argument("--form", choices=("10-K", "10-Q"), default="10-K")
    parser.add_argument(
        "--through-fy", type=int, help="last fiscal year to ingest, inclusive"
    )
    args = parser.parse_args(argv)
    if args.through_fy is not None and (
        not date.min.year <= args.through_fy <= date.max.year
        or (args.since_fy is not None and args.through_fy < args.since_fy)
    ):
        parser.error("--through-fy must be a valid year on or after --since-fy")
    if (
        args.since_fy is not None
        and not date.min.year <= args.since_fy <= date.max.year
    ):
        parser.error("--since-fy must be a year between 1 and 9999")
    return args


def companies_for_args(args: argparse.Namespace) -> tuple[Company, ...]:
    if args.universe == "phase1":
        return PHASE_ONE_UNIVERSE
    if args.all or args.universe == "sprint":
        return SPRINT_UNIVERSE
    return (company_for(args.ticker),)


async def _amain(argv: Sequence[str]) -> None:
    args = parse_args(argv)
    settings = get_settings()
    require_real_user_agent(settings.edgar_user_agent)
    companies = companies_for_args(args)
    embedder = BgeEmbedder.from_settings(settings)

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
                    embedder,
                    api_base_url=settings.edgar_api_base_url,
                    archives_base_url=settings.edgar_archives_base_url,
                    rebuild_chunks=args.rebuild_chunks,
                    rebuild_sections=args.rebuild_sections,
                    since_fy=args.since_fy,
                    through_fy=args.through_fy,
                    form_type=args.form,
                    refresh_feeds=client.refresh_feeds if args.refresh_feeds else None,
                )
    finally:
        await engine.dispose()

    for ticker, (n_filings, n_facts, n_sections, n_chunks) in results.items():
        print(
            f"{ticker}: +{n_filings} filings, +{n_facts} facts, "
            f"+{n_sections} sections, +{n_chunks} chunks"
        )


def main() -> None:
    asyncio.run(_amain(sys.argv[1:]))


if __name__ == "__main__":
    main()
