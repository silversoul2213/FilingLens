"""Deterministic calculations over SEC filing facts."""

from typing import Annotated

from fastapi import APIRouter, Depends

from agents.table import (
    QueryPlan,
    TableError,
    TableFactReader,
    execute_table,
)
from api.calculations import CalculationResponse
from api.deps import get_fact_reader
from api.errors import CalculationUnavailableError, ErrorEnvelope

router = APIRouter()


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
