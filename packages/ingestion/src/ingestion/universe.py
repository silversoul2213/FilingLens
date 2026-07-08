"""The pinned 5-company sprint universe (docs/PROJECT_FACTS.md).

Narrowed to a tag-consistent 5 for the 3-day thin slice. Track A ingestion and
the Day-2 golden set both key off this ticker → CIK → revenue-tag mapping; a
wrong CIK or tag silently yields empty facts for a company, so this is the one
place the mapping is encoded in code (source of truth is PROJECT_FACTS).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Company:
    """One company in the sprint ingestion universe.

    ``cik`` is 10-digit zero-padded (SEC canonical, matching PROJECT_FACTS and the
    frozen ``Chunk.cik`` note). ``revenue_tag`` is the ``us-gaap`` XBRL tag THIS
    company uses for annual revenue — it differs across filers (``Revenues`` vs
    ``RevenueFromContractWithCustomerExcludingAssessedTax``), and a wrong tag
    silently yields empty facts.
    """

    ticker: str
    cik: str
    revenue_tag: str

    @property
    def cik_int(self) -> int:
        """CIK as an int (no leading zeros) — the form the Archives URL path uses."""
        return int(self.cik)


SPRINT_UNIVERSE: tuple[Company, ...] = (
    # AAPL & MSFT switched off us-gaap:Revenues years ago (AAPL after FY2018,
    # MSFT ~FY2010); their current revenue is tagged RevenueFromContract... like
    # GOOGL/META. Only NVDA still files us-gaap:Revenues. (Corrected 2026-07-08
    # against live CompanyConcept data; see docs/PROJECT_FACTS.md.)
    Company(
        "AAPL",
        "0000320193",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
    ),
    Company(
        "MSFT",
        "0000789019",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
    ),
    Company("NVDA", "0001045810", "Revenues"),
    Company(
        "GOOGL",
        "0001652044",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
    ),
    Company(
        "META",
        "0001326801",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
    ),
)

_BY_TICKER: dict[str, Company] = {
    company.ticker: company for company in SPRINT_UNIVERSE
}


def company_for(ticker: str) -> Company:
    """Look up a universe company by ticker. Raises ``KeyError`` if not pinned."""
    return _BY_TICKER[ticker]
