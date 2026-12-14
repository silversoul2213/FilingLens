"""Compare Item 1A from two original annual SEC filings."""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from api.deps import get_embedder_factory, get_section_reader
from api.errors import AppError, ErrorEnvelope, NotFoundError
from api.repos.sections import SqlSectionReader
from common.retrieval_types import Embedder
from retrieval.risk_diff import RiskChange, compare_risks

router = APIRouter()


class RiskDateError(AppError):
    code = "invalid_risk_years"
    http_status = 422


class RiskComparison(BaseModel):
    ticker: str
    base_year: int
    current_year: int
    base_accession: str
    current_accession: str
    base_filing_url: str
    current_filing_url: str
    changes: list[RiskChange]


def _compare(
    previous: str, current: str, load: Callable[[], Embedder]
) -> list[RiskChange]:
    return compare_risks(previous, current, load())


@router.get(
    "/risk-factors",
    responses={404: {"model": ErrorEnvelope}},
)
async def risk_factors(
    ticker: Annotated[str, Query(pattern=r"^[A-Z]{1,5}$")],
    base_year: Annotated[int, Query(ge=1900, le=2100)],
    current_year: Annotated[int, Query(ge=1900, le=2100)],
    reader: Annotated[SqlSectionReader, Depends(get_section_reader)],
    load_embedder: Annotated[Callable[[], Embedder], Depends(get_embedder_factory)],
) -> RiskComparison:
    if base_year >= current_year:
        raise RiskDateError("Select an earlier base fiscal year")
    sections = await reader.annual_risk_sections(ticker, base_year, current_year)
    if sections is None:
        raise NotFoundError("Both original annual risk-factor sections are required")
    previous, current = sections
    changes = await run_in_threadpool(
        _compare, previous.text, current.text, load_embedder
    )
    return RiskComparison(
        ticker=ticker,
        base_year=base_year,
        current_year=current_year,
        base_accession=previous.accession,
        current_accession=current.accession,
        base_filing_url=previous.filing_url,
        current_filing_url=current.filing_url,
        changes=changes,
    )
