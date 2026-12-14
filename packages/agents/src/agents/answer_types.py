"""Domain types for the fast-path cited answer.

Frozen dataclasses, mirroring ``common.retrieval_types`` conventions: pure data,
no I/O, no framework imports. ``Citation.char_start``/``char_end`` are offsets
into the SECTION's normalized text (the chunker's contract), not the raw filing.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from common.retrieval_types import Chunk

AbstainReason = Literal[
    "no_chunks", "insufficient_evidence", "no_supported_claims", "verification_failed"
]


@dataclass(frozen=True, slots=True)
class Citation:
    """A resolved pointer from a claim back to one retrieved chunk."""

    chunk_id: str
    filing_accession: str
    section_key: str
    chunk_index: int
    char_start: int  # offsets into the section's normalized text
    char_end: int
    quote: str  # the cited chunk's full text (source-panel payload)
    ticker: str
    form_type: str
    fiscal_year: int
    cik: str | None = None

    @classmethod
    def from_chunk(cls, chunk: Chunk) -> Citation:
        return cls(
            chunk_id=chunk.chunk_id,
            filing_accession=chunk.filing_accession,
            section_key=chunk.section_key,
            chunk_index=chunk.chunk_index,
            char_start=chunk.char_start,
            char_end=chunk.char_end,
            quote=chunk.text,
            ticker=chunk.ticker,
            form_type=chunk.form_type,
            fiscal_year=chunk.fiscal_year,
            cik=chunk.cik,
        )


@dataclass(frozen=True, slots=True)
class FactEvidence:
    """Raw XBRL fact for an annual monetary claim in the cited filing."""

    taxonomy: str
    tag: str
    unit: str
    value: Decimal
    period_end: date
    period_start: date | None = None


@dataclass(frozen=True, slots=True)
class Claim:
    """One cited segment of the answer; indexes point into AnswerResult.citations."""

    text: str
    citation_indexes: tuple[int, ...]
    fact: FactEvidence | None = None


@dataclass(frozen=True, slots=True)
class AnswerResult:
    """The parsed, validated outcome of one answer attempt.

    ``status == "answered"`` implies at least one claim, each carrying at least
    one citation. ``abstained`` carries the reason and empty claims/citations.
    """

    status: Literal["answered", "abstained"]
    answer: str | None
    claims: tuple[Claim, ...]
    citations: tuple[Citation, ...]
    abstain_reason: AbstainReason | None
