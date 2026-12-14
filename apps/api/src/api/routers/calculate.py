"""Deterministic calculations over SEC filing facts."""

from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, field_serializer

from agents.table import (
    FactInput,
    Operation,
    QueryPlan,
    TableError,
    TableFactReader,
    TableResult,
    execute_table,
)
from api.deps import get_fact_reader
from api.errors import CalculationUnavailableError, ErrorEnvelope

router = APIRouter()


class CalculationInput(FactInput):
    taxonomy: str
    tag: str
    unit: str
    value: Decimal
    period_end: date
    period_start: date | None

    @field_serializer("value", when_used="json")
    def _plain_decimal(self, value: Decimal) -> str:
        return format(value, "f")


class CalculationResponse(BaseModel):
    operation: Operation
    value: Decimal
    unit: str
    inputs: list[CalculationInput]

    @field_serializer("value", when_used="json")
    def _plain_decimal(self, value: Decimal) -> str:
        return format(value, "f")

    @classmethod
    def from_result(
        cls, operation: Operation, result: TableResult
    ) -> "CalculationResponse":
        return cls(
            operation=operation,
            value=result.value,
            unit=result.unit,
            inputs=[
                CalculationInput(
                    ticker=entry.source.ticker,
                    fiscal_year=entry.source.fiscal_year,
                    fiscal_period=entry.source.fiscal_period,
                    accession=entry.source.accession,
                    metric=entry.source.metric,
                    taxonomy=entry.fact.taxonomy,
                    tag=entry.fact.tag,
                    unit=entry.fact.unit,
                    value=entry.fact.value,
                    period_end=entry.fact.period_end,
                    period_start=entry.fact.period_start,
                )
                for entry in result.inputs
            ],
        )


@router.post(
    "/calculate",
    responses={
        409: {
            "model": ErrorEnvelope,
            "description": "The indexed facts cannot support this calculation.",
        }
    },
)
async def calculate(
    plan: QueryPlan, reader: Annotated[TableFactReader, Depends(get_fact_reader)]
) -> CalculationResponse:
    """Execute a fiscal-period calculation with exact accession provenance."""
    try:
        result = await execute_table(plan, reader)
    except TableError as exc:
        raise CalculationUnavailableError(str(exc)) from exc
    return CalculationResponse.from_result(plan.operation, result)
