"""SEC submissions discovery for original annual and quarterly filings.

Annual filings in the pinned universe use their report end-year. Quarter labels
come from companyfacts for the same accession and report end, including quarters
that close in the calendar year before the company's fiscal year.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date

from ingestion.universe import Company
from ingestion.xbrl import QuarterContexts


@dataclass(frozen=True, slots=True)
class ParsedFiling:
    """One SEC filing, mapped to the ``filings`` table shape (CONTRACT §3)."""

    cik: str
    ticker: str
    accession_number: str
    form_type: str
    fiscal_year: int
    fiscal_period: str
    filed_date: date
    period_end_date: date
    primary_doc_url: str


@dataclass(frozen=True, slots=True)
class ParsedAmendment:
    accession_number: str
    cik: str
    ticker: str
    form_type: str
    filed_date: date
    period_end_date: date | None
    primary_doc_url: str | None


def submission_archives(
    company: Company, submissions_json: str, since_fy: int
) -> list[str]:
    """Select submission pages by filing date, which may follow the report year."""
    names = []
    for shard in json.loads(submissions_json)["filings"]["files"]:
        if date.fromisoformat(shard["filingTo"]).year < since_fy:
            continue
        name = str(shard["name"])
        if not re.fullmatch(rf"CIK{company.cik}-submissions-[0-9]+\.json", name):
            raise ValueError(
                f"Unexpected SEC submissions archive name for {company.ticker}"
            )
        names.append(name)
    return names


def discover_filings(
    company: Company,
    submissions_json: str,
    *,
    archives_base_url: str,
    since_fy: int | None = None,
    through_fy: int | None = None,
    quarters: QuarterContexts | None = None,
    amendments: dict[str, ParsedAmendment] | None = None,
) -> list[ParsedFiling]:
    """Select annual filings by default, or use XBRL periods for quarterly filings."""
    data = json.loads(submissions_json)
    # The SEC serves archived pages as bare columns, without the recent wrapper.
    recent = data["filings"]["recent"] if "filings" in data else data
    forms = recent["form"]
    accessions = recent["accessionNumber"]
    filing_dates = recent["filingDate"]
    report_dates = recent["reportDate"]
    primary_docs = recent["primaryDocument"]

    columns = (forms, accessions, filing_dates, report_dates, primary_docs)
    if any(not isinstance(col, list) or len(col) != len(forms) for col in columns):
        raise ValueError(f"Incomplete SEC submissions columns for {company.ticker}")

    filings: list[ParsedFiling] = []
    selected_form = "10-K" if quarters is None else "10-Q"
    # A quarter in FY2026 can already have been filed in calendar 2025.
    earliest_filed_year = since_fy
    if since_fy is not None and quarters is not None:
        earliest_filed_year = since_fy - 1
    for i, form in enumerate(forms):
        if amendments is not None and form in {"10-K/A", "10-Q/A"}:
            accession = accessions[i]
            amendments.setdefault(
                accession,
                ParsedAmendment(
                    accession,
                    company.cik,
                    company.ticker,
                    form,
                    date.fromisoformat(filing_dates[i]),
                    date.fromisoformat(report_dates[i]) if report_dates[i] else None,
                    _primary_doc_url(
                        archives_base_url, company.cik_int, accession, primary_docs[i]
                    )
                    if primary_docs[i]
                    else None,
                ),
            )
        if form != selected_form:  # exact match — excludes "10-K/A" amendments
            continue
        filed_date = date.fromisoformat(filing_dates[i])
        if earliest_filed_year is not None and filed_date.year < earliest_filed_year:
            continue
        accession = accessions[i]
        period_end = date.fromisoformat(report_dates[i])
        fiscal_year, fiscal_period = period_end.year, "FY"
        if through_fy is not None and period_end.year > through_fy + 1:
            continue
        if quarters is not None:
            context = quarters.get((accession, report_dates[i]))
            if context is None:
                raise ValueError(f"Missing or ambiguous fiscal quarter for {accession}")
            fiscal_year, fiscal_period = context.fiscal_year, context.fiscal_period
        if since_fy is not None and fiscal_year < since_fy:
            continue
        if through_fy is not None and fiscal_year > through_fy:
            continue
        filings.append(
            ParsedFiling(
                cik=company.cik,
                ticker=company.ticker,
                accession_number=accession,
                form_type=form,
                fiscal_year=fiscal_year,
                fiscal_period=fiscal_period,
                filed_date=filed_date,
                period_end_date=period_end,
                primary_doc_url=_primary_doc_url(
                    archives_base_url, company.cik_int, accession, primary_docs[i]
                ),
            )
        )
    return filings


def _primary_doc_url(
    archives_base_url: str, cik_int: int, accession: str, primary_document: str
) -> str:
    # Archives path uses the integer CIK and the accession with dashes removed.
    accession_nodash = accession.replace("-", "")
    path = f"edgar/data/{cik_int}/{accession_nodash}/{primary_document}"
    return f"{archives_base_url}/{path}"
