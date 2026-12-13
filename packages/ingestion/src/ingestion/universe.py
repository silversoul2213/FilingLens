"""Pinned issuers for the original Phase 1 corpus and five-issuer sprint."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Company:
    """One company in the ingestion universe.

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
    # the original GOOGL/META fixtures. NVDA uses us-gaap:Revenues.
    # Keep the sprint tags used by the fixture benchmark.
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

PHASE_ONE_UNIVERSE: tuple[Company, ...] = SPRINT_UNIVERSE + (
    Company(
        "AMZN", "0001018724", "RevenueFromContractWithCustomerExcludingAssessedTax"
    ),
    Company(
        "AVGO", "0001730168", "RevenueFromContractWithCustomerExcludingAssessedTax"
    ),
    Company("ORCL", "0001341439", "Revenues"),
    Company("CRM", "0001108524", "RevenueFromContractWithCustomerExcludingAssessedTax"),
    Company("ADBE", "0000796343", "Revenues"),
    Company("AMD", "0000002488", "RevenueFromContractWithCustomerExcludingAssessedTax"),
    Company(
        "INTC", "0000050863", "RevenueFromContractWithCustomerExcludingAssessedTax"
    ),
    Company(
        "CSCO", "0000858877", "RevenueFromContractWithCustomerExcludingAssessedTax"
    ),
    Company("QCOM", "0000804328", "Revenues"),
    Company("TXN", "0000097476", "RevenueFromContractWithCustomerExcludingAssessedTax"),
    Company("IBM", "0000051143", "Revenues"),
    Company("NOW", "0001373715", "RevenueFromContractWithCustomerExcludingAssessedTax"),
    Company("INTU", "0000896878", "Revenues"),
    Company("MU", "0000723125", "RevenueFromContractWithCustomerExcludingAssessedTax"),
    Company(
        "AMAT", "0000006951", "RevenueFromContractWithCustomerExcludingAssessedTax"
    ),
    Company("ADI", "0000006281", "RevenueFromContractWithCustomerExcludingAssessedTax"),
    Company(
        "LRCX", "0000707549", "RevenueFromContractWithCustomerExcludingAssessedTax"
    ),
    Company(
        "KLAC", "0000319201", "RevenueFromContractWithCustomerExcludingAssessedTax"
    ),
    Company(
        "PANW", "0001327567", "RevenueFromContractWithCustomerExcludingAssessedTax"
    ),
    Company(
        "SNPS", "0000883241", "RevenueFromContractWithCustomerExcludingAssessedTax"
    ),
)

_BY_TICKER: dict[str, Company] = {
    company.ticker: company for company in PHASE_ONE_UNIVERSE
}


def company_for(ticker: str) -> Company:
    """Look up a universe company by ticker. Raises ``KeyError`` if not pinned."""
    return _BY_TICKER[ticker]
