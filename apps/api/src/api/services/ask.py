"""Fast-path /ask use-case: retrieve → cited synthesis → verification.

The service depends only on seams (``Retriever``, ``AnswerModel``) so every
unit test runs offline. Abstention is a *successful* outcome; only model
config/upstream failures raise (as typed AppErrors for the envelope handler).
Log hygiene: question text is never logged — only its hash, token counts, and
the prompt hash (apps/api/CLAUDE.md).
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Protocol, runtime_checkable

import structlog

from agents.answer_types import AbstainReason, AnswerResult
from agents.citations import resolve_answer
from agents.comparison import compare_annual
from agents.context import build_context, render_user_message
from agents.prompting import load_prompt, prompt_hash
from agents.question import AnnualComparison, QuestionScope, scope_question
from agents.synthesizer import (
    AnswerModel,
    AnswerModelConfigError,
    AnswerModelUpstreamError,
)
from agents.table import TableFactReader, TableResult
from api.errors import ModelUnavailableError, UpstreamModelError
from common.cost import estimate_model_cost
from common.retrieval_types import RetrievedChunk, SearchFilters

logger = structlog.get_logger()


@runtime_checkable
class Retriever(Protocol):
    """Async seam over retrieval; production offloads to a threadpool."""

    async def retrieve(
        self, query: str, filters: SearchFilters, k: int
    ) -> list[RetrievedChunk]: ...


class Verifier(Protocol):
    async def verify(
        self, result: AnswerResult, scope: QuestionScope
    ) -> AnswerResult: ...


@dataclass(frozen=True, slots=True)
class AskMeta:
    """Per-request accounting; model/tokens are None when the model never ran."""

    model: str | None
    latency_ms: int
    input_tokens: int | None
    output_tokens: int | None
    prompt_hash: str | None = None
    cost_usd: Decimal | None = None


@dataclass(frozen=True, slots=True)
class AskOutcome:
    result: AnswerResult
    meta: AskMeta
    calculation: TableResult | None = None


def _question_fingerprint(question: str) -> str:
    return hashlib.sha256(question.encode("utf-8")).hexdigest()[:12]


class AnswerService:
    """Orchestrates the fast path; all heavy lifting lives behind the seams."""

    def __init__(
        self,
        retriever: Retriever,
        model: AnswerModel,
        *,
        top_k: int,
        max_context_chunks: int,
        verifier: Verifier | None = None,
        table_reader: TableFactReader | None = None,
    ) -> None:
        self._retriever = retriever
        self._model = model
        self._top_k = top_k
        self._max_context_chunks = max_context_chunks
        self._verifier = verifier
        self._table_reader = table_reader

    async def ask(self, question: str, filters: SearchFilters) -> AskOutcome:
        started = time.perf_counter()
        scope = (
            scope_question(question, filters) if self._verifier is not None else None
        )
        if scope is not None:
            if scope.conflicts:
                return _abstain_without_model(question, started, "no_chunks")
            if scope.comparison is not None and self._table_reader is not None:
                return await self._ask_comparison(
                    question,
                    started,
                    scope.comparison,
                    scope.filters,
                    self._table_reader,
                )
            if scope.requests_amount and scope.lookup is None:
                return _abstain_without_model(
                    question, started, "insufficient_evidence"
                )
            filters = scope.filters
        chunks = await self._retriever.retrieve(question, filters, self._top_k)
        retrieval_ms = _elapsed_ms(started)

        if not chunks:
            # Abstain before spending a model call — there is nothing to cite.
            return _abstain_without_model(question, started, "no_chunks")

        context = build_context(chunks, max_chunks=self._max_context_chunks)
        system = load_prompt("answer_v2" if self._verifier is not None else "answer_v1")
        model_started = time.perf_counter()
        try:
            reply = await self._model.generate(
                system=system, user=render_user_message(context, question)
            )
        except AnswerModelConfigError as exc:
            # Client-safe generic message; the cause stays in the chained exc.
            raise ModelUnavailableError(
                "Answer model is unavailable or misconfigured"
            ) from exc
        except AnswerModelUpstreamError as exc:
            raise UpstreamModelError(
                "Answer model is temporarily unavailable; retry shortly"
            ) from exc

        synthesis_ms = _elapsed_ms(model_started)
        verification_started = time.perf_counter()
        result = resolve_answer(
            reply.text, context.by_tag, require_complete=scope is not None
        )
        if self._verifier is not None and scope is not None:
            result = await self._verifier.verify(result, scope)
        meta = AskMeta(
            model=reply.model,
            latency_ms=_elapsed_ms(started),
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            prompt_hash=prompt_hash(system),
            cost_usd=estimate_model_cost(
                reply.model, reply.input_tokens, reply.output_tokens
            ),
        )
        logger.info(
            "ask_completed",
            status=result.status,
            abstain_reason=result.abstain_reason,
            model=reply.model,
            prompt_hash=meta.prompt_hash,
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            question_sha256=_question_fingerprint(question),
            latency_ms=meta.latency_ms,
            retrieval_ms=retrieval_ms,
            synthesis_ms=synthesis_ms,
            verification_ms=_elapsed_ms(verification_started),
            cost_usd=format(meta.cost_usd, "f") if meta.cost_usd is not None else None,
            chunks=len(chunks),
            claims=len(result.claims),
        )
        return AskOutcome(result=result, meta=meta)

    async def _ask_comparison(
        self,
        question: str,
        started: float,
        comparison: AnnualComparison,
        filters: SearchFilters,
        table_reader: TableFactReader,
    ) -> AskOutcome:
        async def search(year: int) -> list[RetrievedChunk]:
            return await self._retriever.retrieve(
                f"{comparison.ticker} FY{year} consolidated {comparison.metric}",
                replace(filters, fiscal_year=year),
                self._top_k,
            )

        base, current = await asyncio.gather(
            search(comparison.base_year), search(comparison.current_year)
        )
        computed = await compare_annual(comparison, base, current, table_reader)
        if computed is None:
            return _abstain_without_model(question, started, "insufficient_evidence")
        result, table = computed
        meta = AskMeta(None, _elapsed_ms(started), None, None, cost_usd=Decimal("0"))
        logger.info(
            "ask_completed",
            status=result.status,
            path="annual_comparison",
            question_sha256=_question_fingerprint(question),
            latency_ms=meta.latency_ms,
            cost_usd="0",
            chunks=len(base) + len(current),
            claims=len(result.claims),
        )
        return AskOutcome(result, meta, table)


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _abstain_without_model(
    question: str, started: float, reason: AbstainReason
) -> AskOutcome:
    logger.info(
        "ask_completed",
        status="abstained",
        abstain_reason=reason,
        question_sha256=_question_fingerprint(question),
        chunks=0,
    )
    return AskOutcome(
        AnswerResult("abstained", None, (), (), reason),
        AskMeta(None, _elapsed_ms(started), None, None, cost_usd=Decimal("0")),
    )
