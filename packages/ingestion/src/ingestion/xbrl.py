"""Parse companyfacts into raw Decimal facts with provenance and fiscal periods.

Annual durations and fiscal-year-end instants retain their comparative years.
For selected 10-Qs, use the filing's fiscal focus and its exact current reporting
window. A six- or nine-month duration has a separate YTD period label.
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


@dataclass(frozen=True, slots=True)
class QuarterContext:
    fiscal_year: int
    fiscal_period: str
    starts: dict[str, str]


# A comparative in companyfacts carries the fiscal label of the filing. Callers
# select only (accession, reportDate) from submissions before storing these facts.
QuarterContexts = dict[tuple[str, str], QuarterContext]


def read_concepts(
    companyfacts_json: str, *, expected_cik: str | None = None
) -> dict[str, Any]:
    data = json.loads(companyfacts_json, parse_float=Decimal)
    if expected_cik is not None:
        if not isinstance(data, dict) or str(data.get("cik")).zfill(10) != expected_cik:
            raise ValueError("Unexpected issuer in SEC companyfacts")
        if not isinstance(data.get("facts"), dict) or not data["facts"].get(_TAXONOMY):
            raise ValueError("Missing us-gaap taxonomy in SEC companyfacts")
    return dict(data.get("facts", {}).get(_TAXONOMY, {}))


def quarter_contexts(company: Company, concepts: dict[str, Any]) -> QuarterContexts:
    """Anchor each window to this issuer's reported consolidated revenue dates."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    revenue_tags = {
        company.revenue_tag,
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
    }
    for tag in revenue_tags:
        for row in concepts.get(tag, {}).get("units", {}).get("USD", []):
            if (
                row["form"] == "10-Q"
                and row.get("fp") in ("Q1", "Q2", "Q3")
                and isinstance(row.get("fy"), int)
            ):
                groups.setdefault((row["accn"], row["end"]), []).append(row)

    contexts: QuarterContexts = {}
    for key, rows in groups.items():
        labels = {(r["fy"], r["fp"]) for r in rows}
        if len(labels) != 1:
            continue
        fiscal_year, fp = labels.pop()
        end = date.fromisoformat(key[1])
        starts = {}
        for row in rows:
            start = row["start"]
            days = (end - date.fromisoformat(start)).days + 1
            if 80 <= days <= 100:
                starts[start] = fp
            elif (fp == "Q2" and 170 <= days <= 195) or (
                fp == "Q3" and 255 <= days <= 285
            ):
                starts[start] = fp + "_YTD"
        expected = {fp} if fp == "Q1" else {fp, fp + "_YTD"}
        if set(starts.values()) == expected and len(starts) == len(expected):
            contexts[key] = QuarterContext(fiscal_year, fp, starts)
    return contexts


def parse_quarter_facts(
    company: Company, concepts: dict[str, Any], selected: QuarterContexts
) -> list[ParsedFact]:
    """Keep current report-end instants and durations matching actual fiscal windows."""
    rows: dict[tuple[str, str, str, str | None, str], ParsedFact] = {}
    for tag, concept in concepts.items():
        for unit, facts in concept.get("units", {}).items():
            for fact in facts:
                context = selected.get((fact["accn"], fact["end"]))
                if context is None or fact["form"] != "10-Q":
                    continue
                start = fact.get("start")
                period = (
                    context.fiscal_period
                    if start is None
                    else context.starts.get(start)
                )
                if period is None:
                    continue
                row = _to_parsed_fact(
                    company, tag, unit, fact, context.fiscal_year, period
                )
                key = (row.accession_number, tag, unit, start, fact["end"])
                if key in rows and rows[key].value != row.value:
                    raise ValueError(f"Conflicting quarterly XBRL values for {key}")
                rows[key] = row
    return list(rows.values())


def parse_company_facts(company: Company, companyfacts_json: str) -> list[ParsedFact]:
    """Return the company's annual (FY) us-gaap facts from its companyfacts JSON."""
    return parse_annual_facts(company, read_concepts(companyfacts_json))


def parse_annual_facts(company: Company, concepts: dict[str, Any]) -> list[ParsedFact]:
    # Pass 1: the set of fiscal-year-end dates, from annual-duration facts (any
    # tag) — these anchor which balance-sheet instants are FY-end balances.
    fiscal_year_ends: set[str] = set()
    for concept in concepts.values():
        for facts in concept.get("units", {}).values():
            for fact in facts:
                if fact["form"] not in {"10-Q/A", "10-K/A"} and _is_annual_duration(
                    fact
                ):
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
                if fact["form"] in {"10-K/A", "10-Q/A"}:
                    continue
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
    company: Company,
    tag: str,
    unit: str,
    fact: dict[str, Any],
    fiscal_year: int | None = None,
    fiscal_period: str = "FY",
) -> ParsedFact:
    end = date.fromisoformat(fact["end"])
    start = fact.get("start")
    return ParsedFact(
        cik=company.cik,
        taxonomy=_TAXONOMY,
        tag=tag,
        unit=unit,
        fiscal_year=end.year if fiscal_year is None else fiscal_year,
        fiscal_period=fiscal_period,
        start_date=date.fromisoformat(start) if start is not None else None,
        end_date=end,
        value=to_decimal(fact["val"]),
        accession_number=fact["accn"],
        form_type=fact["form"],
        frame=fact.get("frame"),
    )
