"""The pinned 5-company sprint universe (docs/PROJECT_FACTS.md).

Track A ingestion and the Day-2 golden set both key off this ticker → CIK →
revenue-tag mapping; a wrong CIK or tag silently yields empty facts for a
company. Expected values here are transcribed BY HAND from PROJECT_FACTS (the
human-supplied source of truth), independent of the module under test.
"""

from __future__ import annotations

import pytest

from ingestion.universe import SPRINT_UNIVERSE, company_for

# ticker -> (10-digit zero-padded CIK, us-gaap annual-revenue tag), from
# docs/PROJECT_FACTS.md §"Tickers (5 — sprint universe)".
EXPECTED = {
    "AAPL": ("0000320193", "RevenueFromContractWithCustomerExcludingAssessedTax"),
    "MSFT": ("0000789019", "RevenueFromContractWithCustomerExcludingAssessedTax"),
    "NVDA": ("0001045810", "Revenues"),
    "GOOGL": ("0001652044", "RevenueFromContractWithCustomerExcludingAssessedTax"),
    "META": ("0001326801", "RevenueFromContractWithCustomerExcludingAssessedTax"),
}


def test_universe_has_exactly_the_five_pinned_companies() -> None:
    assert {c.ticker for c in SPRINT_UNIVERSE} == set(EXPECTED)
    assert len(SPRINT_UNIVERSE) == len(EXPECTED)


def test_universe_cik_and_revenue_tag_match_project_facts() -> None:
    for company in SPRINT_UNIVERSE:
        expected_cik, expected_tag = EXPECTED[company.ticker]
        assert company.cik == expected_cik
        assert company.revenue_tag == expected_tag


def test_universe_ciks_are_ten_digit_zero_padded() -> None:
    for company in SPRINT_UNIVERSE:
        assert len(company.cik) == 10
        assert company.cik.isdigit()


def test_cik_int_strips_leading_zeros_for_archive_urls() -> None:
    # The Archives URL path uses the integer CIK (no leading zeros).
    assert company_for("AAPL").cik_int == 320193
    assert company_for("NVDA").cik_int == 1045810


def test_company_for_returns_the_named_company() -> None:
    company = company_for("NVDA")
    assert company.ticker == "NVDA"
    assert company.cik == "0001045810"


def test_company_for_rejects_unknown_ticker() -> None:
    with pytest.raises(KeyError):
        company_for("TSLA")


def test_company_is_immutable() -> None:
    from dataclasses import FrozenInstanceError

    company = company_for("AAPL")
    field = "ticker"
    with pytest.raises(FrozenInstanceError):
        setattr(company, field, "MSFT")
