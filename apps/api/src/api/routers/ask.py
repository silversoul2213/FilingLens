"""POST /ask — HTTP boundary of the cited fast-path answerer (shapes only).

Abstention is a 200 with ``status="abstained"`` (a correct outcome, not an
error); non-2xx is reserved for the error envelope. Citation ``char_start`` /
``char_end`` are offsets into the *section's* normalized text — the exact span
the citation resolves to, paired with ``quote`` (the cited chunk verbatim) so
the web source panel needs no extra fetch.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from api.deps import get_answer_service
from api.errors import AppError, ErrorBody
from api.services.ask import AnswerService, AskOutcome
from common.retrieval_types import SearchFilters

router = APIRouter()
logger = structlog.get_logger()


class AskFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticker: str | None = None
    form_type: Literal["10-K", "10-Q"] | None = None
    fiscal_year: int | None = None
    section_key: str | None = None


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=3, max_length=2000)
    filters: AskFilters | None = None

    @field_validator("question", mode="before")
    @classmethod
    def _strip_question(cls, value: object) -> object:
        # Strip BEFORE constraints so a whitespace-only question fails min_length.
        return value.strip() if isinstance(value, str) else value


class CitationOut(BaseModel):
    chunk_id: str
    accession: str
    section_key: str
    chunk_index: int
    char_start: int = Field(
        description=(
            "Offset into the section's NORMALIZED text (section-relative, "
            "not filing-relative)."
        )
    )
    char_end: int
    quote: str
    ticker: str
    form_type: str
    fiscal_year: int


class ClaimOut(BaseModel):
    text: str
    citation_indexes: list[int]


class AskMetaOut(BaseModel):
    # `model` here is the answer model's name, not a pydantic namespace clash.
    model_config = ConfigDict(protected_namespaces=())

    model: str | None
    latency_ms: int
    input_tokens: int | None
    output_tokens: int | None


class AskResponse(BaseModel):
    status: Literal["answered", "abstained"]
    answer: str | None
    claims: list[ClaimOut]
    citations: list[CitationOut]
    abstain_reason: (
        Literal["no_chunks", "insufficient_evidence", "no_supported_claims"] | None
    )
    meta: AskMetaOut


def _to_response(outcome: AskOutcome) -> AskResponse:
    result = outcome.result
    return AskResponse(
        status=result.status,
        answer=result.answer,
        claims=[
            ClaimOut(text=c.text, citation_indexes=list(c.citation_indexes))
            for c in result.claims
        ],
        citations=[
            CitationOut(
                chunk_id=c.chunk_id,
                accession=c.filing_accession,
                section_key=c.section_key,
                chunk_index=c.chunk_index,
                char_start=c.char_start,
                char_end=c.char_end,
                quote=c.quote,
                ticker=c.ticker,
                form_type=c.form_type,
                fiscal_year=c.fiscal_year,
            )
            for c in result.citations
        ],
        abstain_reason=result.abstain_reason,
        meta=AskMetaOut(
            model=outcome.meta.model,
            latency_ms=outcome.meta.latency_ms,
            input_tokens=outcome.meta.input_tokens,
            output_tokens=outcome.meta.output_tokens,
        ),
    )


def _filters(req: AskRequest) -> SearchFilters:
    return SearchFilters(
        ticker=req.filters.ticker if req.filters else None,
        form_type=req.filters.form_type if req.filters else None,
        fiscal_year=req.filters.fiscal_year if req.filters else None,
        section_key=req.filters.section_key if req.filters else None,
    )


@router.post("/ask", response_model=AskResponse)
async def ask(
    req: AskRequest,
    service: Annotated[AnswerService, Depends(get_answer_service)],
) -> AskResponse:
    outcome = await service.ask(req.question, _filters(req))
    return _to_response(outcome)


async def _ask_events(req: AskRequest, service: AnswerService) -> AsyncIterator[str]:
    task = asyncio.create_task(service.ask(req.question, _filters(req)))
    try:
        yield ": heartbeat\n\n"
        while not task.done():
            finished, _ = await asyncio.wait({task}, timeout=10)
            if not finished:
                yield ": heartbeat\n\n"
        response = _to_response(task.result())
    except AppError as exc:
        error = ErrorBody(code=exc.code, message=exc.message)
        yield f"event: error\ndata: {error.model_dump_json()}\n\n"
    except Exception:
        logger.exception("ask_stream_failed")
        error = ErrorBody(code="internal_error", message="Internal Server Error")
        yield f"event: error\ndata: {error.model_dump_json()}\n\n"
    else:
        yield f"event: result\ndata: {response.model_dump_json()}\n\n"
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@router.post(
    "/ask/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
)
async def ask_stream(
    req: AskRequest,
    service: Annotated[AnswerService, Depends(get_answer_service)],
) -> StreamingResponse:
    """Send heartbeats while working, then one verified result or one error."""
    return StreamingResponse(
        _ask_events(req, service),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
