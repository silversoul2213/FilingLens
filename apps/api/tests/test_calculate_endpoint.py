"""Calculation requests maintain operand provenance and fail closed."""

from datetime import date
from decimal import Decimal

import httpx
import pytest
from fastapi import FastAPI

from agents.answer_types import FactEvidence
from agents.table import FiscalPeriod
from api.deps import get_fact_reader

_BASE = {
    "ticker": "AAPL",
    "fiscal_year": 2023,
    "accession": "0000320193-23-000106",
    "metric": "revenue",
}
_CURRENT = {**_BASE, "fiscal_year": 2024, "accession": "0000320193-24-000123"}


class FactFixture:
    async def reported_fact(
        self,
        accession: str,
        ticker: str,
        fiscal_year: int,
        fiscal_period: FiscalPeriod,
        metric: str,
    ) -> FactEvidence | None:
        if ticker != "AAPL" or fiscal_period != "FY" or metric != "revenue":
            return None
        entries = {
            (str(_BASE["accession"]), 2023): (383_285_000_000, date(2023, 9, 30)),
            (str(_CURRENT["accession"]), 2024): (391_035_000_000, date(2024, 9, 28)),
        }
        if (accession, fiscal_year) not in entries:
            return None
        value, end = entries[accession, fiscal_year]
        return FactEvidence(
            taxonomy="us-gaap",
            tag="RevenueFromContractWithCustomerExcludingAssessedTax",
            unit="USD",
            value=Decimal(value),
            period_end=end,
        )


@pytest.fixture(autouse=True)
def use_fact_fixture(app: FastAPI) -> None:
    app.dependency_overrides[get_fact_reader] = FactFixture


async def test_calculation_returns_decimal_and_operand_evidence(
    client: httpx.AsyncClient,
) -> None:
    response = await client.post(
        "/calculate", json={"operation": "delta", "inputs": [_BASE, _CURRENT]}
    )

    assert response.status_code == 200
    assert response.json() == {
        "operation": "delta",
        "value": "7750000000",
        "unit": "USD",
        "inputs": [
            {
                **source,
                "fiscal_period": "FY",
                "period_start": None,
                "taxonomy": "us-gaap",
                "tag": "RevenueFromContractWithCustomerExcludingAssessedTax",
                "unit": "USD",
                "value": value,
                "period_end": end,
            }
            for source, value, end in (
                (_BASE, "383285000000", "2023-09-30"),
                (_CURRENT, "391035000000", "2024-09-28"),
            )
        ],
    }


async def test_calculation_rejects_mismatched_accession(
    client: httpx.AsyncClient,
) -> None:
    wrong = {**_BASE, "accession": "0000320193-22-000108"}
    response = await client.post(
        "/calculate", json={"operation": "delta", "inputs": [wrong, _CURRENT]}
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "calculation_unavailable"
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]


async def test_calculation_rejects_invalid_shape(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/calculate", json={"operation": "sum", "inputs": [_BASE]}
    )

    assert response.status_code == 422
