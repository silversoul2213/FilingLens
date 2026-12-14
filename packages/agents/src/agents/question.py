"""Resolve explicit filing filters and identify supported annual lookups."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import cast

from agents.table import Metric
from common.retrieval_types import SearchFilters

_COMPANY_NAMES = {
    "AAPL": r"apple(?: inc\.?)?|aapl",
    "MSFT": r"microsoft(?: corporation)?|msft",
    "NVDA": r"nvidia(?: corporation)?|nvda",
    "GOOGL": r"alphabet(?: inc\.?)?|google|googl|goog",
    "META": r"meta(?: platforms(?: inc\.?)?)?",
    "ADBE": r"adobe(?: inc\.?)?|adbe",
    "ADI": r"analog devices(?: inc\.?)?|adi",
    "AMAT": r"applied materials(?: inc\.?)?|amat",
    "AMD": r"advanced micro devices(?: inc\.?)?|amd",
    "AMZN": r"amazon(?:\.com)?(?: inc\.?)?|amzn",
    "AVGO": r"broadcom(?: inc\.?)?|avgo",
    "CRM": r"salesforce(?: inc\.?)?|crm",
    "CSCO": r"cisco(?: systems(?: inc\.?)?)?|csco",
    "IBM": r"international business machines(?: corporation)?|ibm",
    "INTC": r"intel(?: corporation)?|intc",
    "INTU": r"intuit(?: inc\.?)?|intu",
    "KLAC": r"kla(?: corporation)?|klac",
    "LRCX": r"lam research(?: corporation)?|lrcx",
    "MU": r"micron(?: technology(?: inc\.?)?)?|(?-i:MU)",
    "NOW": r"servicenow(?: inc\.?)?|(?-i:NOW)",
    "ORCL": r"oracle(?: corporation)?|orcl",
    "PANW": r"palo alto networks(?: inc\.?)?|panw",
    "QCOM": r"qualcomm(?: incorporated)?|qcom",
    "SNPS": r"synopsys(?: inc\.?)?|snps",
    "TXN": r"texas instruments(?: incorporated)?|txn",
}
_METRIC_NAMES = {
    "revenue": r"revenues?|net sales",
    "net income": r"net (?:income|earnings|profit|loss)",
    "operating income": r"operating (?:income|profit|loss)|income from operations",
    "research and development expense": (
        r"(?:research (?:and|&) development|r\s*&\s*d)"
        r"(?: expenses?| spending| costs?)?"
    ),
    "total assets": r"(?:total )?assets",
    "diluted earnings per share": r"diluted (?:earnings per share|eps)",
}
_YEAR_TOKEN = r"(?:fy[ -]*|fiscal (?:year )?)?([0-9]{4})"
_ANNUAL_DELTA = re.compile(
    rf"(?:(?:by )?how much|how) did (?:consolidated |annual |total )*change "
    rf"from {_YEAR_TOKEN} to {_YEAR_TOKEN}(?:,? in (?:usd|dollars))?\??"
)
_FISCAL_YEAR = re.compile(r"\b(?:fy[\s-]*)?((?:19|20|21)[0-9]{2})\b")
_LOOKUP_PREFIX = re.compile(
    r"^(?:how much|by how much|what (?:was|were|is|are|amount|net|total|"
    r"operating|revenue|assets|diluted|research)|give me|show me|report)\b"
)
_LOOKUP_WORDS = frozenset(
    [
        "a",
        "amount",
        "an",
        "annual",
        "are",
        "as",
        "at",
        "by",
        "company",
        "consolidated",
        "did",
        "dollars",
        "end",
        "financial",
        "fiscal",
        "for",
        "from",
        "give",
        "how",
        "in",
        "incurred",
        "is",
        "its",
        "me",
        "much",
        "now",
        "of",
        "on",
        "please",
        "report",
        "reported",
        "show",
        "spend",
        "spent",
        "stated",
        "the",
        "to",
        "total",
        "usd",
        "value",
        "was",
        "were",
        "what",
        "which",
        "year",
        "yearly",
    ]
)


@dataclass(frozen=True, slots=True)
class AnnualLookup:
    ticker: str
    fiscal_year: int
    metric: str


@dataclass(frozen=True, slots=True)
class AnnualComparison:
    ticker: str
    base_year: int
    current_year: int
    metric: Metric


@dataclass(frozen=True, slots=True)
class QuestionScope:
    filters: SearchFilters
    lookup: AnnualLookup | None
    conflicts: bool
    requests_amount: bool
    comparison: AnnualComparison | None = None


def _mentions(text: str, names: dict[str, str]) -> tuple[set[str], str]:
    matches: set[str] = set()
    for name, variants in names.items():
        pattern = rf"\b(?:{variants})(?:'s)?\b"
        text, count = re.subn(pattern, " ", text, flags=re.IGNORECASE)
        if count:
            matches.add(name)
    return matches, text


def scope_question(question: str, filters: SearchFilters) -> QuestionScope:
    apostrophes = question.replace("’", "'")
    companies, without_companies = _mentions(apostrophes, _COMPANY_NAMES)
    metrics, remaining = _mentions(without_companies.lower(), _METRIC_NAMES)
    text = apostrophes.lower()
    years = {int(fiscal_year) for fiscal_year in _FISCAL_YEAR.findall(text)}
    explicit_ticker = next(iter(companies)) if len(companies) == 1 else None
    explicit_year = next(iter(years)) if len(years) == 1 else None
    filter_ticker = filters.ticker.strip().upper() if filters.ticker else None
    conflicts = (
        bool(companies) and filter_ticker is not None and filter_ticker not in companies
    ) or (
        bool(years)
        and filters.fiscal_year is not None
        and filters.fiscal_year not in years
    )
    constrained = replace(
        filters,
        ticker=filter_ticker or explicit_ticker,
        fiscal_year=filters.fiscal_year
        if filters.fiscal_year is not None
        else explicit_year,
    )

    if not metrics:
        return QuestionScope(constrained, None, conflicts, False)

    remaining = re.sub(r"\b(?:us|u\.s\.)\s+dollars\b", "dollars", remaining)
    remaining = remaining.replace("company's", "company")
    residual_words = set(re.findall(r"[a-z0-9]+", _FISCAL_YEAR.sub(" ", remaining)))
    plain_lookup = residual_words <= _LOOKUP_WORDS
    requests_amount = plain_lookup or bool(_LOOKUP_PREFIX.match(text))
    ticker = constrained.ticker
    fiscal_year = constrained.fiscal_year
    comparison = _ANNUAL_DELTA.fullmatch(" ".join(remaining.split()))
    if (
        comparison is not None
        and ticker in _COMPANY_NAMES
        and len(companies) <= 1
        and len(metrics) == 1
        and constrained.form_type in (None, "10-K")
        and not conflicts
    ):
        base, current = map(int, comparison.groups())
        if 1900 <= base < current <= 2100 and fiscal_year in (None, current):
            plan = AnnualComparison(
                ticker, base, current, cast(Metric, next(iter(metrics)))
            )
            return QuestionScope(
                replace(constrained, form_type="10-K"), None, False, True, plan
            )
    lookup = (
        AnnualLookup(ticker, fiscal_year, next(iter(metrics)))
        if (
            plain_lookup
            and ticker in _COMPANY_NAMES
            and fiscal_year is not None
            and len(companies) <= 1
            and len(years) <= 1
            and len(metrics) == 1
            and constrained.form_type in (None, "10-K")
        )
        else None
    )
    if lookup is not None:
        constrained = replace(constrained, form_type="10-K")
    return QuestionScope(constrained, lookup, conflicts, requests_amount)
