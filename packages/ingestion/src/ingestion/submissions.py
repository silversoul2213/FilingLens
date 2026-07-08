"""Submissions discovery — SEC filing-list JSON → 10-K ParsedFiling rows.

Reads the columnar ``filings.recent`` arrays from a company's submissions JSON,
keeps the annual 10-K filings (thin scope — 10-Q sections are deferred), and
builds each filing's primary-document URL on www.sec.gov. ``ticker`` and the
zero-padded ``cik`` come from the universe (they are not per-filing in EDGAR);
``fiscal_year`` is the calendar year of the period-end ``reportDate``, which
equals the XBRL fiscal year for every company in the pinned universe.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date

from ingestion.universe import Company


@dataclass(frozen=True, slots=True)
class ParsedFiling:
    """One 10-K filing, mapped to the ``filings`` table shape (CONTRACT §3)."""

    cik: str
    ticker: str
    accession_number: str
    form_type: str
    fiscal_year: int
    fiscal_period: str
    filed_date: date
    period_end_date: date
    primary_doc_url: str


def discover_filings(
    company: Company,
    submissions_json: str,
    *,
    archives_base_url: str,
) -> list[ParsedFiling]:
    """Return the company's 10-K filings parsed from its submissions JSON."""
    recent = json.loads(submissions_json)["filings"]["recent"]
    forms = recent["form"]
    accessions = recent["accessionNumber"]
    filing_dates = recent["filingDate"]
    report_dates = recent["reportDate"]
    primary_docs = recent["primaryDocument"]

    filings: list[ParsedFiling] = []
    for i, form in enumerate(forms):
        if form != "10-K":  # exact match — excludes "10-K/A" amendments
            continue
        accession = accessions[i]
        period_end = date.fromisoformat(report_dates[i])
        filings.append(
            ParsedFiling(
                cik=company.cik,
                ticker=company.ticker,
                accession_number=accession,
                form_type="10-K",
                fiscal_year=period_end.year,
                fiscal_period="FY",
                filed_date=date.fromisoformat(filing_dates[i]),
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
