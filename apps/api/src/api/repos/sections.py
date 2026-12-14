"""Read normalized filing sections by their stable citation coordinates."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ingestion.models import Filing, Section


@dataclass(frozen=True, slots=True)
class FilingSection:
    accession: str
    section_key: str
    title: str
    text: str


@dataclass(frozen=True, slots=True)
class AnnualRiskSection(FilingSection):
    filing_url: str


class SqlSectionReader:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def read(self, accession: str, section_key: str) -> FilingSection | None:
        statement = (
            select(Section.title, Section.text)
            .join(Filing, Section.filing_id == Filing.id)
            .where(
                Filing.accession_number == accession, Section.section_key == section_key
            )
        )
        async with self._session_factory() as session:
            row = (await session.execute(statement)).one_or_none()
        if row is None:
            return None
        return FilingSection(accession, section_key, row.title, row.text)

    async def annual_risk_sections(
        self, ticker: str, base_year: int, current_year: int
    ) -> tuple[AnnualRiskSection, AnnualRiskSection] | None:
        statement = (
            select(
                Filing.accession_number,
                Section.title,
                Section.text,
                Filing.fiscal_year,
                Filing.primary_doc_url,
            )
            .join(Filing, Section.filing_id == Filing.id)
            .where(
                Filing.ticker == ticker,
                Filing.form_type == "10-K",
                Filing.fiscal_period == "FY",
                Filing.fiscal_year.in_((base_year, current_year)),
                Section.section_key == "item_1a",
            )
            .order_by(Filing.fiscal_year)
        )
        async with self._session_factory() as session:
            rows = (await session.execute(statement)).all()
        if [row.fiscal_year for row in rows] != [base_year, current_year]:
            return None
        previous, current = rows
        return (
            AnnualRiskSection(
                previous.accession_number,
                "item_1a",
                previous.title,
                previous.text,
                previous.primary_doc_url,
            ),
            AnnualRiskSection(
                current.accession_number,
                "item_1a",
                current.title,
                current.text,
                current.primary_doc_url,
            ),
        )
