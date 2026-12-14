"""Typed annual XBRL calculations that retain each operand's filing evidence."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agents.answer_types import FactEvidence
from agents.verification import FactReader

Metric = Literal[
    "revenue",
    "net income",
    "operating income",
    "research and development expense",
    "total assets",
    "diluted earnings per share",
]
Operation = Literal["value", "sum", "delta", "growth_pct", "ratio"]


class TableError(Exception):
    """The calculation lacks the facts or compatible periods and units."""


class AnnualInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    ticker: str = Field(pattern=r"^[A-Z]{1,5}$")
    fiscal_year: int = Field(ge=1900, le=2100)
    accession: str = Field(pattern=r"^[0-9]{10}-[0-9]{2}-[0-9]{6}$")
    metric: Metric


class QueryPlan(BaseModel):
    """Delta, growth and ratio take the base first, followed by the current value."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: Operation
    inputs: tuple[AnnualInput, ...] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def _validate_inputs(self) -> Self:
        op = self.operation
        count = len(self.inputs)
        if op == "sum":
            if count < 2:
                raise ValueError("sum requires at least two facts")
        elif count != (1 if op == "value" else 2):
            raise ValueError(f"wrong number of facts for {op}")
        if len({(r.ticker, r.fiscal_year, r.metric) for r in self.inputs}) != count:
            raise ValueError("each logical fact can appear only once")
        if (
            op in ("sum", "delta", "growth_pct")
            and len({r.metric for r in self.inputs}) != 1
        ):
            raise ValueError(f"{op} requires the same metric for every input")
        if op == "growth_pct":
            base, current = self.inputs
            if base.ticker != current.ticker or base.fiscal_year >= current.fiscal_year:
                raise ValueError(
                    "growth requires two ascending fiscal years for the same issuer"
                )
        return self


@dataclass(frozen=True, slots=True)
class TableInput:
    source: AnnualInput
    fact: FactEvidence


@dataclass(frozen=True, slots=True)
class TableResult:
    value: Decimal
    unit: str
    inputs: tuple[TableInput, ...]


async def execute_table(plan: QueryPlan, reader: FactReader) -> TableResult:
    """Read exact-accession inputs and evaluate the validated operation."""
    inputs: list[TableInput] = []
    for source in plan.inputs:
        fact = await reader.annual_fact(
            source.accession, source.ticker, source.fiscal_year, source.metric
        )
        if fact is None:
            raise TableError(
                f"No fact for {source.ticker} FY{source.fiscal_year} "
                f"{source.metric} in {source.accession}"
            )
        inputs.append(TableInput(source, fact))
    units = {entry.fact.unit for entry in inputs}
    if len(units) != 1:
        raise TableError("Facts must use the same unit")
    unit = units.pop()
    amounts = [entry.fact.value for entry in inputs]
    op = plan.operation
    with localcontext() as ctx:
        # Align Decimal coefficients before adding, even for large raw SEC values.
        scale = min(amount.as_tuple().exponent for amount in amounts)
        ctx.prec = max(
            38, max(amount.adjusted() for amount in amounts) - int(scale) + 5
        )
        if op == "value":
            value = amounts[0]
        elif op == "sum":
            value = sum(amounts, Decimal(0))
        else:
            base, current = amounts
            if op == "delta":
                value = current - base
            elif op == "growth_pct":
                if base <= 0:
                    raise TableError("Growth requires a positive prior amount")
                value, unit = (current - base) * 100 / base, "%"
            else:
                if not base:
                    raise TableError("Ratio requires a nonzero denominator")
                value, unit = current / base, "ratio"
    return TableResult(value, unit, tuple(inputs))
