from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from agents.answer_types import FactEvidence
from agents.table import FiscalPeriod, QueryPlan, TableError, execute_table

_OLD = {
    "accession": "0000320193-23-000106",
    "ticker": "AAPL",
    "fiscal_year": 2023,
    "metric": "revenue",
}
_NEW = {
    "accession": "0000320193-24-000123",
    "ticker": "AAPL",
    "fiscal_year": 2024,
    "metric": "revenue",
}


class FactFixture:
    def __init__(self, previous: str = "125.5", current: str = "150.6") -> None:
        self.values = {
            (2023, "revenue"): FactEvidence(
                "us-gaap", "Revenues", "USD", Decimal(previous), date(2023, 9, 30)
            ),
            (2024, "revenue"): FactEvidence(
                "us-gaap", "Revenues", "USD", Decimal(current), date(2024, 9, 28)
            ),
        }

    async def reported_fact(
        self,
        accession: str,
        ticker: str,
        fiscal_year: int,
        fiscal_period: FiscalPeriod,
        metric: str,
    ) -> FactEvidence | None:
        if fiscal_period == "Q3":
            return FactEvidence(
                "us-gaap",
                "Revenues",
                "USD",
                Decimal("70.5"),
                date(2024, 6, 29),
                date(2024, 3, 31),
            )
        if fiscal_period == "Q3_YTD":
            return FactEvidence(
                "us-gaap",
                "Revenues",
                "USD",
                Decimal("180.6"),
                date(2024, 6, 29),
                date(2023, 10, 1),
            )
        expected = _OLD if fiscal_year == 2023 else _NEW
        if (accession, ticker) != (expected["accession"], expected["ticker"]):
            return None
        return self.values.get((fiscal_year, metric))


@pytest.mark.parametrize(
    ("operation", "expected", "unit"),
    [
        ("sum", "276.1", "USD"),
        ("delta", "25.1", "USD"),
        ("growth_pct", "20", "%"),
        ("ratio", "1.2", "ratio"),
    ],
)
async def test_calculation_uses_raw_decimals_and_preserves_both_sources(
    operation: str, expected: str, unit: str
) -> None:
    plan = QueryPlan.model_validate({"operation": operation, "inputs": [_OLD, _NEW]})
    result = await execute_table(plan, FactFixture())
    assert (result.value, result.unit) == (Decimal(expected), unit)
    assert [entry.source.accession for entry in result.inputs] == [
        _OLD["accession"],
        _NEW["accession"],
    ]
    assert [entry.fact.period_end for entry in result.inputs] == [
        date(2023, 9, 30),
        date(2024, 9, 28),
    ]


async def test_value_preserves_precision() -> None:
    plan = QueryPlan.model_validate({"operation": "value", "inputs": [_NEW]})
    result = await execute_table(plan, FactFixture(current="3.100000001"))
    assert result.value == Decimal("3.100000001")


@pytest.mark.parametrize("base", ["0", "-123.45"])
async def test_growth_requires_a_positive_denominator(base: str) -> None:
    plan = QueryPlan.model_validate({"operation": "growth_pct", "inputs": [_OLD, _NEW]})
    with pytest.raises(TableError, match="positive prior amount"):
        await execute_table(plan, FactFixture(previous=base))


async def test_missing_accession_is_a_typed_failure() -> None:
    plan = QueryPlan.model_validate(
        {
            "operation": "value",
            "inputs": [{**_NEW, "accession": "0000320193-24-000122"}],
        }
    )
    with pytest.raises(TableError, match="No fact for"):
        await execute_table(plan, FactFixture())


@pytest.mark.parametrize(
    "field,value",
    [
        ("metric", "arbitrary table expression"),
        ("accession", "https://example.invalid"),
        ("ticker", "AAPL OR MSFT"),
        ("fiscal_year", 23),
        ("fiscal_period", "Q4"),
    ],
)
def test_plan_rejects_unsupported_selectors(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        QueryPlan.model_validate(
            {"operation": "value", "inputs": [{**_OLD, field: value}]}
        )


@pytest.mark.parametrize(
    ("operation", "inputs"),
    [
        ("execute", [_OLD]),
        ("value", [_OLD, _NEW]),
        ("sum", [_OLD, _OLD]),
        ("growth_pct", [_NEW, _OLD]),
        ("delta", [_OLD, {**_NEW, "metric": "net income"}]),
    ],
)
def test_plan_rejects_invalid_operations_and_operand_combinations(
    operation: str, inputs: list[dict[str, object]]
) -> None:
    with pytest.raises(ValidationError):
        QueryPlan.model_validate({"operation": operation, "inputs": inputs})


async def test_quarter_and_ytd_use_distinct_reported_periods() -> None:
    quarter = {**_NEW, "accession": "0000320193-24-000081", "fiscal_period": "Q3"}
    year_to_date = {**quarter, "fiscal_period": "Q3_YTD"}
    plan = QueryPlan.model_validate(
        {"operation": "delta", "inputs": [quarter, year_to_date]}
    )

    result = await execute_table(plan, FactFixture())

    assert result.value == Decimal("110.1")
    assert [entry.fact.period_start for entry in result.inputs] == [
        date(2024, 3, 31),
        date(2023, 10, 1),
    ]


@pytest.mark.parametrize(
    ("operation", "inputs", "message"),
    [
        (
            "sum",
            [{**_NEW, "fiscal_period": "Q2_YTD"}, {**_NEW, "fiscal_period": "Q1"}],
            "non-overlapping",
        ),
        (
            "growth_pct",
            [{**_OLD, "fiscal_period": "Q2"}, {**_NEW, "fiscal_period": "Q3"}],
            "matching periods",
        ),
    ],
)
def test_plan_rejects_incompatible_periods(
    operation: str, inputs: list[dict[str, object]], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        QueryPlan.model_validate({"operation": operation, "inputs": inputs})
