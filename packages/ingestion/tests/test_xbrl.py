"""parse_company_facts — companyfacts JSON → annual (FY) ParsedFact rows.

Offline against trimmed real companyfacts fixtures (see fixtures/README.md). The
15 expected annual revenue values were hand-read from SEC CompanyConcept data via
jq — independent of the parser under test. AAPL FY2023 (383.285B) and NVDA FY2024
(60.922B, fiscal year ending 2024-01-28) additionally cross-check against
publicly known figures. fiscal_year is derived from the period END-date, so a
single filing's three comparative years stay distinct.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from ingestion.universe import company_for
from ingestion.xbrl import ParsedFact, parse_company_facts

FIXTURES = Path(__file__).parent / "fixtures"

# (ticker, fiscal_year, raw revenue value) — 15 hand-checked annual facts.
EXPECTED_ANNUAL_REVENUE = [
    ("AAPL", 2023, "383285000000"),
    ("AAPL", 2024, "391035000000"),
    ("AAPL", 2025, "416161000000"),
    ("MSFT", 2023, "211915000000"),
    ("MSFT", 2024, "245122000000"),
    ("MSFT", 2025, "281724000000"),
    ("NVDA", 2023, "26974000000"),
    ("NVDA", 2024, "60922000000"),
    ("NVDA", 2025, "130497000000"),
    ("NVDA", 2026, "215938000000"),
    ("GOOGL", 2023, "307394000000"),
    ("GOOGL", 2024, "350018000000"),
    ("META", 2023, "134902000000"),
    ("META", 2024, "164501000000"),
    ("META", 2025, "200966000000"),
]


def _facts_for(ticker: str) -> list[ParsedFact]:
    text = (FIXTURES / f"companyfacts_{ticker.lower()}.json").read_text()
    return parse_company_facts(company_for(ticker), text)


def test_parses_all_15_hand_checked_annual_revenue_values() -> None:
    tickers = {t for t, _, _ in EXPECTED_ANNUAL_REVENUE}
    parsed = {t: _facts_for(t) for t in tickers}

    for ticker, fiscal_year, value in EXPECTED_ANNUAL_REVENUE:
        tag = company_for(ticker).revenue_tag
        values = {
            f.value
            for f in parsed[ticker]
            if f.tag == tag
            and f.fiscal_year == fiscal_year
            and f.fiscal_period == "FY"
            and f.unit == "USD"
        }
        assert Decimal(value) in values, f"{ticker} FY{fiscal_year} revenue"


def test_aapl_fy2023_revenue_matches_original_filing() -> None:
    facts = _facts_for("AAPL")
    tag = company_for("AAPL").revenue_tag
    fy2023 = [
        f
        for f in facts
        if f.tag == tag
        and f.fiscal_year == 2023
        and f.accession_number == "0000320193-23-000106"
    ]

    assert len(fy2023) == 1
    fact = fy2023[0]
    assert fact.value == Decimal("383285000000")  # Apple FY23 net sales, public
    assert fact.end_date == date(2023, 9, 30)
    assert fact.fiscal_period == "FY"
    assert fact.taxonomy == "us-gaap"
    assert fact.form_type == "10-K"
    assert fact.cik == "0000320193"


def test_nvda_fy2024_fiscal_year_derived_from_january_period_end() -> None:
    facts = _facts_for("NVDA")
    fy2024 = [
        f
        for f in facts
        if f.tag == "Revenues"
        and f.fiscal_year == 2024
        and f.accession_number == "0001045810-24-000029"
    ]

    assert len(fy2024) == 1
    fact = fy2024[0]
    # NVDA fiscal 2024 ends 2024-01-28 (fiscal != calendar): the period end-year
    # is the correct fiscal_year even though it is late January.
    assert fact.end_date == date(2024, 1, 28)
    assert fact.fiscal_year == 2024
    assert fact.fiscal_period == "FY"
    assert fact.value == Decimal("60922000000")  # public NVDA FY24 revenue


def test_excludes_quarterly_and_interim_facts() -> None:
    facts = _facts_for("AAPL")

    # Every DURATION fact kept must span a full fiscal year (~350-380 days); no
    # quarterly (~90d) or interim/YTD (~180/270d) period survives. This is the
    # load-bearing guard: widen or drop the annual band and a non-annual duration
    # appears in the output, failing here. (Instants have no start → skipped.)
    for fact in facts:
        if fact.start_date is not None:
            days = (fact.end_date - fact.start_date).days
            assert 350 <= days <= 380, f"non-annual {days}d: {fact.tag} {fact.end_date}"

    # And a discrete AAPL Q1 revenue value (90-day period ending 2023-12-30, not
    # shadowed by any same-(accn,end) sibling) must be absent from the rows.
    revenue_values = {
        f.value for f in facts if f.tag == company_for("AAPL").revenue_tag
    }
    assert Decimal("119575000000") not in revenue_values


def test_instant_fact_keeps_fiscal_year_end_drops_quarter_end() -> None:
    facts = _facts_for("AAPL")
    assets_by_end = {f.end_date: f for f in facts if f.tag == "Assets"}

    # FY-end balance kept, with no start_date (an instant / point-in-time fact).
    fy2023 = assets_by_end[date(2023, 9, 30)]
    assert fy2023.start_date is None
    assert fy2023.value == Decimal("352583000000")
    assert fy2023.fiscal_year == 2023
    assert fy2023.fiscal_period == "FY"
    # A quarter-end balance (2023-12-30) is not a fiscal-year end → excluded.
    assert date(2023, 12, 30) not in assets_by_end


def test_float_val_is_parsed_as_decimal_not_float() -> None:
    facts = _facts_for("AAPL")
    eps = [
        f for f in facts if f.tag == "EarningsPerShareDiluted" and f.fiscal_year == 2023
    ]

    assert len(eps) >= 1
    fact = eps[0]
    assert fact.unit == "USD/shares"
    assert fact.value == Decimal("6.13")  # JSON float 6.13 must be exact Decimal
    assert isinstance(fact.value, Decimal)


def test_no_duplicate_facts_per_accession_and_period() -> None:
    facts = _facts_for("AAPL")
    keys = [(f.accession_number, f.tag, f.unit, f.end_date) for f in facts]

    assert len(keys) == len(set(keys))


def test_duplicate_source_facts_are_collapsed() -> None:
    # companyfacts occasionally lists the identical fact twice; keep exactly one.
    fact = {
        "start": "2022-09-25",
        "end": "2023-09-30",
        "val": 383285000000,
        "accn": "0000320193-23-000106",
        "fy": 2023,
        "fp": "FY",
        "form": "10-K",
    }
    companyfacts = json.dumps(
        {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [fact, dict(fact)]}}}}}
    )

    parsed = parse_company_facts(company_for("NVDA"), companyfacts)

    assert len(parsed) == 1


def test_quarter_periods_follow_filing_focus_through_revenue_tag_changes() -> None:
    from ingestion.xbrl import parse_quarter_facts, quarter_contexts, read_concepts

    company = company_for("AAPL")
    concepts = read_concepts((FIXTURES / "companyfacts_aapl.json").read_text())
    concepts["Revenues"] = concepts.pop(company.revenue_tag)
    key = ("0000320193-24-000006", "2023-12-30")
    context = quarter_contexts(company, concepts)[key]
    assert (context.fiscal_year, context.fiscal_period) == (2024, "Q1")
    rows = parse_quarter_facts(company, concepts, {key: context})
    assert {r.fiscal_period for r in rows} == {"Q1"}
    assert {r.value for r in rows if r.tag == "Revenues"} == {Decimal("119575000000")}
