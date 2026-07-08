"""XBRL facts parser — companyfacts JSON → annual (FY) ParsedFact rows.

Thin scope (Day-1 decision): only ANNUAL facts are loaded — full-fiscal-year
duration facts (revenue, EPS, ...) plus fiscal-year-end balance-sheet instants
(assets, ...). Quarterly and interim (YTD) periods are deferred; the Day-2 golden
set is annual lookups + multi-year comparisons.

Two subtleties this parser gets right:
  * ``fiscal_year`` is derived from the period END-date, NOT the JSON ``fy``
    field. In companyfacts ``fy`` is the *filing's* fiscal year, so a single 10-K
    reports the current year plus two comparatives all under the same ``fy``/
    ``fp``; keying on it collides the dedup tuple and silently drops comparatives.
    The period end-year is the fiscal year for every company in the pinned
    universe (AAPL Sep, MSFT Jun, NVDA Jan, GOOGL/META Dec).
  * ``val`` is parsed with ``parse_float=Decimal`` and coerced through
    ``common.money.to_decimal``, so decimal facts (EPS, ratios) never touch a
    lossy float — ``to_decimal`` rejects ``float`` outright.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from common.money import to_decimal
from ingestion.universe import Company

_TAXONOMY = "us-gaap"
# A full fiscal year is ~52-53 weeks; a duration in this band is treated as annual.
_ANNUAL_MIN_DAYS = 350
_ANNUAL_MAX_DAYS = 380


@dataclass(frozen=True, slots=True)
class ParsedFact:
    """One normalized XBRL fact, mapped to the ``facts`` table shape (CONTRACT §3)."""

    cik: str
    taxonomy: str
    tag: str
    unit: str
    fiscal_year: int
    fiscal_period: str
    start_date: date | None
    end_date: date
    value: Decimal
    accession_number: str
    form_type: str
    frame: str | None


def parse_company_facts(company: Company, companyfacts_json: str) -> list[ParsedFact]:
    """Return the company's annual (FY) us-gaap facts from its companyfacts JSON."""
    data = json.loads(companyfacts_json, parse_float=Decimal)
    concepts: dict[str, Any] = data.get("facts", {}).get(_TAXONOMY, {})

    # Pass 1: the set of fiscal-year-end dates, from annual-duration facts (any
    # tag) — these anchor which balance-sheet instants are FY-end balances.
    fiscal_year_ends: set[str] = set()
    for concept in concepts.values():
        for facts in concept.get("units", {}).values():
            for fact in facts:
                if _is_annual_duration(fact):
                    fiscal_year_ends.add(fact["end"])

    # Pass 2: emit annual durations + FY-end instants, deduped by the natural
    # fact key. `start` is part of the key: a filing can report two facts sharing
    # (accn, tag, unit, end) that differ only by period length (a discrete quarter
    # vs a year-to-date period ending the same day), so without `start` one would
    # be silently dropped if the annual band ever admitted such a pair.
    seen: set[tuple[str, str, str, str | None, str]] = set()
    rows: list[ParsedFact] = []
    for tag, concept in concepts.items():
        for unit, facts in concept.get("units", {}).items():
            for fact in facts:
                if not _is_annual_duration(fact) and not _is_fiscal_year_end_instant(
                    fact, fiscal_year_ends
                ):
                    continue
                key = (fact["accn"], tag, unit, fact.get("start"), fact["end"])
                if key in seen:
                    continue
                seen.add(key)
                rows.append(_to_parsed_fact(company, tag, unit, fact))
    return rows


def _is_annual_duration(fact: dict[str, Any]) -> bool:
    start = fact.get("start")
    if start is None:
        return False
    days = (date.fromisoformat(fact["end"]) - date.fromisoformat(start)).days
    return _ANNUAL_MIN_DAYS <= days <= _ANNUAL_MAX_DAYS


def _is_fiscal_year_end_instant(
    fact: dict[str, Any], fiscal_year_ends: set[str]
) -> bool:
    return fact.get("start") is None and fact["end"] in fiscal_year_ends


def _to_parsed_fact(
    company: Company, tag: str, unit: str, fact: dict[str, Any]
) -> ParsedFact:
    end = date.fromisoformat(fact["end"])
    start = fact.get("start")
    return ParsedFact(
        cik=company.cik,
        taxonomy=_TAXONOMY,
        tag=tag,
        unit=unit,
        fiscal_year=end.year,
        fiscal_period="FY",
        start_date=date.fromisoformat(start) if start is not None else None,
        end_date=end,
        value=to_decimal(fact["val"]),
        accession_number=fact["accn"],
        form_type=fact["form"],
        frame=fact.get("frame"),
    )
