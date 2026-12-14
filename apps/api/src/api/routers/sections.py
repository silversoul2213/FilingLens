"""Expose the normalized source text used by section-relative citations."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict

from api.deps import get_section_reader
from api.errors import ErrorEnvelope, NotFoundError
from api.repos.sections import SqlSectionReader

router = APIRouter()


class SectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    accession: str
    section_key: str
    title: str
    text: str


@router.get(
    "/filings/{accession}/sections/{section_key}",
    responses={404: {"model": ErrorEnvelope}},
)
async def filing_section(
    accession: Annotated[str, Path(pattern=r"^[0-9]{10}-[0-9]{2}-[0-9]{6}$")],
    section_key: Annotated[str, Path(pattern=r"^[a-z0-9_]+$", max_length=40)],
    reader: Annotated[SqlSectionReader, Depends(get_section_reader)],
) -> SectionResponse:
    section = await reader.read(accession, section_key)
    if section is None:
        raise NotFoundError("Filing section is unavailable")
    return SectionResponse.model_validate(section)
