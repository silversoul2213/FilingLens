"""Fail-closed checks for cited annual US GAAP amounts and verbatim prose."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol

from agents.answer_types import AnswerResult, Citation, Claim, FactEvidence
from agents.question import AnnualLookup, QuestionScope
from agents.table import TableFactReader
from common.money import to_decimal
from common.retrieval_types import RetrievedChunk

# These are consolidated annual concepts. A segment, quarterly value, ratio,
# year-over-year change or forecast needs a different verification contract.
_METRICS = {
    "revenue": r"(?:revenue|revenues|net sales)",
    "net income": r"net income",
    "operating income": r"(?:operating income|income from operations)",
    "research and development expense": r"(?:research and development|r&d)",
    "total assets": r"total assets",
    "diluted earnings per share": r"(?:diluted|earnings per share)",
}
_METRIC_PATTERN = "|".join(map(re.escape, _METRICS))
_SCALES = {"thousand": 3, "million": 6, "billion": 9, "trillion": 12}
_NUMBER = r"-?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,18})(?:\.[0-9]{1,6})?"
_ANNUAL_AMOUNT = re.compile(
    rf"(?P<ticker>[A-Z]{{1,5}}) (?P<metric>{_METRIC_PATTERN}) "
    r"in FY(?P<year>[0-9]{4}) "
    rf"was \$(?P<amount>{_NUMBER})(?: (?P<scale>{'|'.join(_SCALES)}|per share))?\."
)
_NON_PROSE = re.compile(
    r"[\d$€£%]|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|"
    r"nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
    r"hundred|thousand|million|billion|trillion|dozen|percent)\b",
    re.IGNORECASE,
)


class FactReader(Protocol):
    async def annual_fact(
        self, accession: str, ticker: str, fiscal_year: int, metric: str
    ) -> FactEvidence | None: ...


def _excerpt_contains_amount(
    quote: str, metric: str, amount: str, scale: str | None
) -> bool:
    if not re.search(rf"\b{_METRICS[metric]}\b", quote, re.IGNORECASE):
        return False

    suffix = rf"\s+{re.escape(scale)}\b" if scale else ""
    boundary = r"(?![\d,]|\.[0-9])"
    figure = rf"\$\s*{re.escape(amount)}{boundary}"
    if scale == "per share":
        # Per-share tables can spell out the unit in a row or column label.
        direct = figure + suffix
        table = (
            r"per share[^\n]*\n[\s\S]{0,160}?"
            rf"\$\s*\n\s*{re.escape(amount)}{boundary}"
        )
        return bool(re.search(rf"(?:{direct}|{table})", quote, re.IGNORECASE))
    if scale:
        table = (
            rf"\$[ \t]*\n\s*{re.escape(amount)}{boundary}"
            r"(?!\s*(?:thousand|million|billion|trillion|per share|%))"
        )
        return bool(re.search(rf"(?:{figure}{suffix}|{table})", quote, re.IGNORECASE))

    # Bare currency is only a raw amount when the excerpt has no unit header
    # or nearby suffix that would change its scale.
    if re.search(r"\bin (?:thousands|millions|billions|trillions)\b", quote, re.I):
        return False
    return bool(
        re.search(
            figure + r"(?!\s*(?:thousand|million|billion|trillion|per share|%))",
            quote,
            re.I,
        )
    )


def _contains_prose_sentence(quote: str, text: str) -> bool:
    # Whitespace in normalized filings wraps around styled spans. Require a
    # complete sentence so dropping something like a negation cannot pass.
    normalized = " ".join(quote.split())
    return bool(re.search(rf"(?:^|[.!?] ){re.escape(text)}(?= |$)", normalized))


async def find_annual_evidence(
    lookup: AnnualLookup, candidates: Sequence[RetrievedChunk], reader: TableFactReader
) -> tuple[Citation, FactEvidence] | None:
    """Find an exact filing quote for an annual ledger value."""
    facts: dict[str, FactEvidence | None] = {}
    for row in candidates:
        chunk = row.chunk
        if (chunk.ticker, chunk.fiscal_year, chunk.form_type) != (
            lookup.ticker,
            lookup.fiscal_year,
            "10-K",
        ):
            continue
        accession = chunk.filing_accession
        if accession not in facts:
            facts[accession] = await reader.reported_fact(
                accession, lookup.ticker, lookup.fiscal_year, "FY", lookup.metric
            )
        fact = facts[accession]
        if fact is None:
            continue
        display_units = (
            ((1, "per share"),)
            if fact.unit == "USD/share"
            else ((1, None), (1_000_000, "million"), (1_000_000_000, "billion"))
        )
        for divisor, label in display_units:
            value = (fact.value / divisor).normalize()
            if any(
                _excerpt_contains_amount(chunk.text, lookup.metric, amount, label)
                for amount in (format(value, "f"), format(value, ",f"))
            ):
                return Citation.from_chunk(chunk), fact
    return None


class ClaimVerifier:
    def __init__(self, facts: FactReader) -> None:
        self._facts = facts

    async def _check(
        self, claim: Claim, citations: tuple[Citation, ...], scope: QuestionScope
    ) -> tuple[tuple[int, ...], FactEvidence | None]:
        text = " ".join(claim.text.split())
        match = _ANNUAL_AMOUNT.fullmatch(text)
        if not match:
            if (
                scope.requests_amount
                or _NON_PROSE.search(text)
                or not text.endswith((".", "!", "?"))
            ):
                return (), None
            supported = tuple(
                index
                for index in claim.citation_indexes
                if _contains_prose_sentence(citations[index].quote, text)
            )
            return supported, None

        ticker, metric, year, amount, scale = match.groups()
        fiscal_year = int(year)
        if scope.lookup != AnnualLookup(ticker, fiscal_year, metric):
            return (), None
        unit = "USD/share" if metric == "diluted earnings per share" else "USD"
        if (unit == "USD/share") != (scale == "per share"):
            return (), None

        displayed = to_decimal(amount.replace(",", ""))
        exponent = _SCALES.get(scale or "", 0)
        precision = (
            Decimal(1).scaleb(-len(amount.partition(".")[2])) if exponent else None
        )
        for index in claim.citation_indexes:
            source = citations[index]
            if (
                source.ticker != ticker
                or source.fiscal_year != fiscal_year
                or source.form_type != "10-K"
                or not _excerpt_contains_amount(source.quote, metric, amount, scale)
            ):
                continue

            fact = await self._facts.annual_fact(
                source.filing_accession, ticker, fiscal_year, metric
            )
            if fact is None or fact.unit != unit:
                continue
            actual = fact.value.scaleb(-exponent)
            if precision is not None:
                actual = actual.quantize(precision, rounding=ROUND_HALF_UP)
            if displayed == actual:
                return (index,), fact

        return (), None

    async def verify(self, result: AnswerResult, scope: QuestionScope) -> AnswerResult:
        if result.status == "abstained":
            return result
        if scope.lookup is not None and len(result.claims) != 1:
            return AnswerResult("abstained", None, (), (), "verification_failed")

        claims: list[Claim] = []
        citations: list[Citation] = []
        reindexed: dict[int, int] = {}
        for claim in result.claims:
            supported, fact = await self._check(claim, result.citations, scope)
            if not supported:
                return AnswerResult("abstained", None, (), (), "verification_failed")
            indexes: list[int] = []
            for index in supported:
                if index not in reindexed:
                    reindexed[index] = len(citations)
                    citations.append(result.citations[index])
                indexes.append(reindexed[index])
            claims.append(replace(claim, citation_indexes=tuple(indexes), fact=fact))

        return replace(
            result,
            answer=" ".join(claim.text for claim in claims),
            claims=tuple(claims),
            citations=tuple(citations),
        )
