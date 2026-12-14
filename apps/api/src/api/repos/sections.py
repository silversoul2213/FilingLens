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
