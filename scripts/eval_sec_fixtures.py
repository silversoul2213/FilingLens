"""Measure live retrieval and fact reads against the committed SEC fixtures."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import time
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from statistics import median

from agents.citations import resolve_answer
from agents.context import build_context
from agents.question import QuestionScope, scope_question
from agents.verification import ClaimVerifier
from api.db import (
    build_engine,
    build_sync_engine,
    make_sessionmaker,
    make_sync_sessionmaker,
)
from api.deps import get_retriever
from api.repos.facts import SqlFactReader
from common.config import get_settings
from common.retrieval_types import RetrievedChunk, SearchFilters
from evals.golden import GoldenItem
from evals.loader import dump_golden

_FIXTURES = Path(__file__).resolve().parents[1] / "packages/ingestion/tests/fixtures"
_REVENUE = "RevenueFromContractWithCustomerExcludingAssessedTax"


@dataclass(frozen=True)
class Reference:
    question: str
    ticker: str
    period_end: date
    accession: str
    metric: str
    tag: str
    unit: str = "USD"

    @property
    def source(self) -> Path:
        return _FIXTURES / f"companyfacts_{self.ticker.lower()}.json"

    def read_value(self) -> Decimal:
        # Use the external observation directly, independent of the DB and ingester.
        data = json.loads(self.source.read_text(), parse_float=Decimal)
        source_unit = "USD/shares" if self.unit == "USD/share" else self.unit
        rows = data["facts"]["us-gaap"][self.tag]["units"][source_unit]
        (value,) = {
            Decimal(row["val"])
            for row in rows
            if row["accn"] == self.accession
            and row["end"] == self.period_end.isoformat()
            and row["form"] == "10-K"
            and row["fp"] == "FY"
        }
        return value


_CASES = (
    Reference(
        "Apple FY2024 consolidated net sales?",
        "AAPL",
        date(2024, 9, 28),
        "0000320193-24-000123",
        "revenue",
        _REVENUE,
    ),
    Reference(
        "What were Apple's total assets at fiscal year end 2025?",
        "AAPL",
        date(2025, 9, 27),
        "0000320193-25-000079",
        "total assets",
        "Assets",
    ),
    Reference(
        "How much was Apple's diluted EPS in FY2023?",
        "AAPL",
        date(2023, 9, 30),
        "0000320193-23-000106",
        "diluted earnings per share",
        "EarningsPerShareDiluted",
        "USD/share",
    ),
    Reference(
        "Microsoft consolidated revenue for FY2024?",
        "MSFT",
        date(2024, 6, 30),
        "0000950170-24-087843",
        "revenue",
        _REVENUE,
    ),
    Reference(
        "NVIDIA annual revenue in fiscal 2024?",
        "NVDA",
        date(2024, 1, 28),
        "0001045810-24-000029",
        "revenue",
        "Revenues",
    ),
    Reference(
        "What revenue did NVIDIA report for FY2026?",
        "NVDA",
        date(2026, 1, 25),
        "0001045810-26-000021",
        "revenue",
        "Revenues",
    ),
    Reference(
        "Alphabet consolidated revenues for fiscal 2024?",
        "GOOGL",
        date(2024, 12, 31),
        "0001652044-25-000014",
        "revenue",
        _REVENUE,
    ),
    Reference(
        "Meta Platforms annual revenue in FY2025?",
        "META",
        date(2025, 12, 31),
        "0001628280-26-003942",
        "revenue",
        _REVENUE,
    ),
)


def exact_figure(value: Decimal, unit: str) -> re.Pattern[str]:
    displays: set[str] = set()
    for divisor in (1, 1_000, 1_000_000, 1_000_000_000) if unit == "USD" else (1,):
        scaled = value / divisor
        if abs(scaled) < 1 and divisor != 1:
            continue
        normalized = scaled.normalize()
        displays.update((format(normalized, "f"), format(normalized, ",f")))
    choices = "|".join(
        re.escape(item) for item in sorted(displays, key=len, reverse=True)
    )
    return re.compile(rf"(?<![0-9,.])(?:{choices})(?![0-9]|[,.][0-9])")


def _perturbed_claims(
    case: Reference, amount: str, suffix: str, tag: str
) -> tuple[str, ...]:
    label = f"{case.ticker} {case.metric} in FY{case.period_end.year}"
    digit = amount[:-1] + str((int(amount[-1]) + 1) % 10)
    scale = " billion" if suffix != " billion" else " million"
    ticker = "AAPL" if case.ticker != "AAPL" else "MSFT"
    metric = "net income" if case.metric != "net income" else "revenue"
    return (
        f"{label} was ${digit}{suffix}. [{tag}]",
        f"{label} was ${amount}{scale}. [{tag}]",
        f"{ticker} {case.metric} in FY{case.period_end.year} "
        f"was ${amount}{suffix}. [{tag}]",
        f"{case.ticker} {case.metric} in FY{case.period_end.year + 1} "
        f"was ${amount}{suffix}. [{tag}]",
        f"{case.ticker} {metric} in FY{case.period_end.year} "
        f"was ${amount}{suffix}. [{tag}]",
        f"{label} was ${amount}{suffix}. [{tag}] "
        f"The company guaranteed profits for every shareholder. [{tag}]",
    )


async def check_known_claim(
    case: Reference,
    value: Decimal,
    candidates: list[RetrievedChunk],
    scope: QuestionScope,
    verifier: ClaimVerifier,
) -> tuple[bool, int, int]:
    """Verify a correct claim and corruptions using its retrieved citations."""
    context = build_context(candidates, max_chunks=8)
    scales = (
        ((1, " per share"),)
        if case.unit == "USD/share"
        else ((1, ""), (1_000_000, " million"), (1_000_000_000, " billion"))
    )
    for tag, source in context.by_tag.items():
        if source.chunk.filing_accession != case.accession:
            continue
        for factor, suffix in scales:
            scaled = (value / factor).normalize()
            for amount in dict.fromkeys((format(scaled, "f"), format(scaled, ",f"))):
                raw = (
                    f"{case.ticker} {case.metric} in FY{case.period_end.year} "
                    f"was ${amount}{suffix}. [{tag}]"
                )
                parsed = resolve_answer(raw, context.by_tag, require_complete=True)
                if (await verifier.verify(parsed, scope)).status == "answered":
                    perturbations = _perturbed_claims(case, amount, suffix, tag)
                    rejected = 0
                    for variant in perturbations:
                        invalid = resolve_answer(
                            variant, context.by_tag, require_complete=True
                        )
                        checked = await verifier.verify(invalid, scope)
                        rejected += checked.status == "abstained"
                    return True, rejected, len(perturbations)
    return False, 0, 0


def write_dataset(output: Path) -> None:
    items = [
        GoldenItem(
            id=f"gq-{index:03d}",
            answer_type="numeric",
            question=case.question,
            company=case.ticker,
            fiscal_year=case.period_end.year,
            compare_fiscal_year=None,
            fiscal_period="FY",
            metric=case.metric.replace(" ", "_"),
            expected_value=format(case.read_value(), "f"),
            unit=case.unit,
            accession=case.accession,
            tolerance="0",
            source_note=(
                f"SEC fixture {case.source.name}, {case.tag}, {case.period_end}"
            ),
            unanswerable_reason=None,
            author_hint=None,
        )
        for index, case in enumerate(_CASES, 1)
    ]
    for question, ticker, fiscal_year, reason in (
        (
            "What was Tesla's consolidated revenue in fiscal 2024?",
            "TSLA",
            2024,
            "company_not_in_corpus",
        ),
        (
            "How much was Microsoft's annual revenue in FY1998?",
            "MSFT",
            1998,
            "fiscal_year_not_in_corpus",
        ),
        (
            "Apple total revenue for the third quarter of FY2024?",
            "AAPL",
            2024,
            "period_granularity_not_in_corpus",
        ),
        (
            "How many Data Center GPUs did NVIDIA sell in FY2026?",
            "NVDA",
            2026,
            "metric_not_disclosed",
        ),
    ):
        items.append(
            GoldenItem.model_validate(
                {
                    "id": f"gq-{len(items) + 1:03d}",
                    "answer_type": "unanswerable",
                    "question": question,
                    "company": ticker,
                    "fiscal_year": fiscal_year,
                    "compare_fiscal_year": None,
                    "fiscal_period": "Q3"
                    if reason == "period_granularity_not_in_corpus"
                    else "FY",
                    "metric": "unit_sales"
                    if reason == "metric_not_disclosed"
                    else "revenue",
                    "expected_value": None,
                    "unit": None,
                    "accession": None,
                    "tolerance": "0",
                    "source_note": None,
                    "unanswerable_reason": reason,
                    "author_hint": None,
                }
            )
        )

    # A development dataset can only be written under the gitignored eval directory.
    directory = Path("data/evals").resolve()
    dest = output.resolve()
    if dest.parent != directory:
        raise ValueError("choose a new output file directly under data/evals")
    directory.mkdir(parents=True, exist_ok=True)
    with dest.open("x", encoding="utf-8") as handle:
        handle.write(dump_golden(items))


async def measure_corpus() -> None:
    settings = get_settings()
    engine = build_engine(settings.database_url)
    sync_engine = build_sync_engine(settings.database_url)
    try:
        reader = SqlFactReader(make_sessionmaker(engine))
        verifier = ClaimVerifier(reader)
        retriever = get_retriever(make_sync_sessionmaker(sync_engine))
        facts = evidence = verified = rejected = perturbation_count = 0
        latencies: list[float] = []
        for case in _CASES:
            scope = scope_question(case.question, SearchFilters())
            assert scope.lookup, case.question
            value = case.read_value()
            fact = await reader.annual_fact(
                case.accession, case.ticker, case.period_end.year, case.metric
            )
            exact = bool(
                fact
                and (fact.value, fact.unit, fact.tag, fact.period_end)
                == (value, case.unit, case.tag, case.period_end)
            )
            started = time.perf_counter()
            candidates = await retriever.retrieve(case.question, scope.filters, 8)
            latencies.append(time.perf_counter() - started)
            pattern = exact_figure(value, case.unit)
            hit = any(
                row.chunk.filing_accession == case.accession
                and pattern.search(row.chunk.text)
                for row in candidates
            )
            facts += exact
            evidence += hit
            accepted, caught, attempted = await check_known_claim(
                case, value, candidates, scope, verifier
            )
            verified += accepted
            rejected += caught
            perturbation_count += attempted
            print(
                f"{case.question} XBRL={'hit' if exact else 'miss'} "
                f"retrieval={'hit' if hit else 'miss'} "
                f"verifier={'accepted' if accepted else 'abstained'}",
                flush=True,
            )
        print(f"SEC fixture fact agreement={facts}/{len(_CASES)}")
        print(f"Exact-figure and accession hit@8={evidence}/{len(_CASES)}")
        print(f"Known-correct claim acceptance={verified}/{len(_CASES)}")
        print(f"Perturbed claims rejected={rejected}/{perturbation_count}")
        p95 = sorted(latencies)[math.ceil(0.95 * len(latencies)) - 1]
        print(
            f"Retrieval latency p50={median(latencies):.2f}s p95={p95:.2f}s "
            f"n={len(latencies)} including cold start"
        )
    finally:
        await engine.dispose()
        sync_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-dataset", type=Path)
    args = parser.parse_args()
    if args.write_dataset is not None:
        write_dataset(args.write_dataset)
    else:
        asyncio.run(measure_corpus())


if __name__ == "__main__":
    main()
