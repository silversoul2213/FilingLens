"""Compute a cited change between two annual filing facts."""

from collections.abc import Sequence

from agents.answer_types import AnswerResult, Claim
from agents.question import AnnualComparison, AnnualLookup
from agents.table import (
    FactInput,
    QueryPlan,
    TableError,
    TableFactReader,
    TableResult,
    execute_table,
)
from agents.verification import find_annual_evidence
from common.retrieval_types import RetrievedChunk


async def compare_annual(
    comparison: AnnualComparison,
    base_chunks: Sequence[RetrievedChunk],
    current_chunks: Sequence[RetrievedChunk],
    facts: TableFactReader,
) -> tuple[AnswerResult, TableResult] | None:
    base, current = comparison.base_year, comparison.current_year
    ticker, metric = comparison.ticker, comparison.metric
    before = await find_annual_evidence(
        AnnualLookup(ticker, base, metric), base_chunks, facts
    )
    after = await find_annual_evidence(
        AnnualLookup(ticker, current, metric), current_chunks, facts
    )
    if before is None or after is None:
        return None
    operands = (before, after)
    plan = QueryPlan(
        operation="delta",
        inputs=tuple(
            FactInput(
                accession=citation.filing_accession,
                ticker=ticker,
                fiscal_year=citation.fiscal_year,
                metric=metric,
            )
            for citation, _ in operands
        ),
    )
    try:
        table = await execute_table(plan, facts)
    except TableError:
        return None
    if tuple(entry.fact for entry in table.inputs) != (before[1], after[1]):
        return None

    currency = f"${format(table.value, ',f')}"
    unit = " per share" if table.unit == "USD/share" else ""
    text = (
        f"{ticker} {metric} changed by {currency}{unit} from FY{base} to FY{current}."
    )
    result = AnswerResult(
        status="answered",
        answer=text,
        claims=(Claim(text, (0, 1)),),
        citations=(before[0], after[0]),
        abstain_reason=None,
    )
    return result, table
