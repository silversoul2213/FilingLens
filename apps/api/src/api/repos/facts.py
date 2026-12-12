"""Read verifiable facts from the same filing the answer cites."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents.answer_types import FactEvidence
from ingestion.models import Fact, Filing
from ingestion.universe import company_for

_TAGS = {
    "net income": "NetIncomeLoss",
    "operating income": "OperatingIncomeLoss",
    "research and development expense": "ResearchAndDevelopmentExpense",
    "total assets": "Assets",
    "diluted earnings per share": "EarningsPerShareDiluted",
}


class SqlFactReader:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def annual_fact(
        self, accession: str, ticker: str, fiscal_year: int, metric: str
    ) -> FactEvidence | None:
        try:
            company = company_for(ticker)
        except KeyError:
            return None

        tag: str | None
        if metric == "revenue":
            tag = (
                "SalesRevenueNet"
                if ticker == "AAPL" and fiscal_year < 2018
                else company.revenue_tag
            )
        else:
            tag = _TAGS.get(metric)
        if tag is None:
            return None

        per_share = metric == "diluted earnings per share"
        source_unit = "USD/shares" if per_share else "USD"
        statement = (
            select(Fact)
            .join(Filing, Fact.accession_number == Filing.accession_number)
            .where(
                Filing.accession_number == accession,
                Filing.ticker == ticker,
                Filing.cik == company.cik,
                Filing.form_type == "10-K",
                Filing.fiscal_year == fiscal_year,
                Fact.cik == company.cik,
                Fact.form_type == "10-K",
                Fact.end_date == Filing.period_end_date,
                Fact.fiscal_year == fiscal_year,
                Fact.fiscal_period == "FY",
                Fact.taxonomy == "us-gaap",
                Fact.tag == tag,
                Fact.unit == source_unit,
            )
        )
        # The parser only loads full-year durations and year-end instants.
        statement = statement.where(
            Fact.start_date.is_(None)
            if metric == "total assets"
            else Fact.start_date.is_not(None)
        )

        async with self._session_factory() as session:
            row = (await session.scalars(statement)).one_or_none()
        if row is None:
            return None
        unit = "USD/share" if per_share else row.unit
        return FactEvidence(row.taxonomy, row.tag, unit, row.value, row.end_date)
