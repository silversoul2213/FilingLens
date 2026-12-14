"""Typed XBRL calculations that retain each operand's filing evidence."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Literal, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agents.answer_types import FactEvidence

Metric = Literal[
    "revenue",
    "net income",
    "operating income",
    "research and development expense",
    "total assets",
    "diluted earnings per share",
]
Operation = Literal["value", "sum", "delta", "growth_pct", "ratio"]
FiscalPeriod = Literal["FY", "Q1", "Q2", "Q3", "Q2_YTD", "Q3_YTD"]

_PERIOD_QUARTERS: dict[FiscalPeriod, tuple[int, ...]] = {
    "FY": (1, 2, 3, 4),
    "Q1": (1,),
    "Q2": (2,),
    "Q3": (3,),
    "Q2_YTD": (1, 2),
    "Q3_YTD": (1, 2, 3),
}


class TableFactReader(Protocol):
    async def reported_fact(
        self,
        accession: str,
        ticker: str,
        fiscal_year: int,
        fiscal_period: FiscalPeriod,
        metric: str,
    ) -> FactEvidence | None: ...


class TableError(Exception):
    """The calculation lacks the facts or compatible periods and units."""


class FactInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    ticker: str = Field(pattern=r"^[A-Z]{1,5}$")
    fiscal_year: int = Field(ge=1900, le=2100)
    accession: str = Field(pattern=r"^[0-9]{10}-[0-9]{2}-[0-9]{6}$")
    metric: Metric
    fiscal_period: FiscalPeriod = "FY"


class QueryPlan(BaseModel):
    """Delta, growth and ratio take the base first, followed by the current value."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: Operation
    inputs: tuple[FactInput, ...] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def _validate_inputs(self) -> Self:
        op = self.operation
        count = len(self.inputs)
        if op == "sum":
            if count < 2:
                raise ValueError("sum requires at least two facts")
        elif count != (1 if op == "value" else 2):
            raise ValueError(f"wrong number of facts for {op}")
        selectors = {
            (fact.ticker, fact.fiscal_year, fact.fiscal_period, fact.metric)
            for fact in self.inputs
        }
        if len(selectors) != count:
            raise ValueError("each logical fact can appear only once")
        if (
            op in ("sum", "delta", "growth_pct")
            and len({r.metric for r in self.inputs}) != 1
        ):
            raise ValueError(f"{op} requires the same metric for every input")
        if op == "sum":
            covered: dict[tuple[str, int], set[int]] = {}
            for fact in self.inputs:
                quarters = covered.setdefault((fact.ticker, fact.fiscal_year), set())
                operand = _PERIOD_QUARTERS[fact.fiscal_period]
                if quarters.intersection(operand):
                    raise ValueError("sum requires non-overlapping periods per issuer")
                quarters.update(operand)
        if op == "growth_pct":
            base, current = self.inputs
            if (
                base.ticker != current.ticker
                or base.fiscal_year >= current.fiscal_year
                or base.fiscal_period != current.fiscal_period
            ):
                raise ValueError("growth requires matching periods in ascending years")
        return self


@dataclass(frozen=True, slots=True)
class TableInput:
    source: FactInput
    fact: FactEvidence


@dataclass(frozen=True, slots=True)
class TableResult:
    value: Decimal
    unit: str
    inputs: tuple[TableInput, ...]


async def execute_table(plan: QueryPlan, reader: TableFactReader) -> TableResult:
    """Read exact-accession inputs and evaluate the validated operation."""
    inputs: list[TableInput] = []
    for source in plan.inputs:
        fact = await reader.reported_fact(
            source.accession,
            source.ticker,
            source.fiscal_year,
            source.fiscal_period,
            source.metric,
        )
        if fact is None:
            raise TableError(
                f"No fact for {source.ticker} FY{source.fiscal_year} "
                f"{source.fiscal_period} {source.metric} in {source.accession}"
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
