"""Fast-path /ask use-case: retrieve → rerank → cited synthesis → abstain.

The service depends only on seams (``Retriever``, ``AnswerModel``) so every
unit test runs offline. Abstention is a *successful* outcome; only model
config/upstream failures raise (as typed AppErrors for the envelope handler).
Log hygiene: question text is never logged — only its hash, token counts, and
the prompt hash (apps/api/CLAUDE.md).
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import structlog

from agents.answer_types import AnswerResult
from agents.citations import resolve_answer
from agents.context import build_context, render_user_message
from agents.prompting import load_prompt, prompt_hash
from agents.synthesizer import (
    AnswerModel,
    AnswerModelConfigError,
    AnswerModelUpstreamError,
)
from api.errors import ModelUnavailableError, UpstreamModelError
from common.retrieval_types import RetrievedChunk, SearchFilters

logger = structlog.get_logger()


@runtime_checkable
class Retriever(Protocol):
    """Async seam over retrieve+rerank; production offloads to a threadpool."""

    async def retrieve(
        self, query: str, filters: SearchFilters, k: int
    ) -> list[RetrievedChunk]: ...


class Verifier(Protocol):
    async def verify(self, result: AnswerResult) -> AnswerResult: ...


@dataclass(frozen=True, slots=True)
class AskMeta:
    """Per-request accounting; model/tokens are None when the model never ran."""

    model: str | None
    latency_ms: int
    input_tokens: int | None
    output_tokens: int | None
    prompt_hash: str | None = None


@dataclass(frozen=True, slots=True)
class AskOutcome:
    result: AnswerResult
    meta: AskMeta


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
    ) -> None:
        self._retriever = retriever
        self._model = model
        self._top_k = top_k
        self._max_context_chunks = max_context_chunks
        self._verifier = verifier

    async def ask(self, question: str, filters: SearchFilters) -> AskOutcome:
        started = time.perf_counter()
        chunks = await self._retriever.retrieve(question, filters, self._top_k)

        if not chunks:
            # Abstain before spending a model call — there is nothing to cite.
            result = AnswerResult(
                status="abstained",
                answer=None,
                claims=(),
                citations=(),
                abstain_reason="no_chunks",
            )
            meta = AskMeta(
                model=None,
                latency_ms=_elapsed_ms(started),
                input_tokens=None,
                output_tokens=None,
            )
            logger.info(
                "ask_completed",
                status=result.status,
                abstain_reason=result.abstain_reason,
                question_sha256=_question_fingerprint(question),
                chunks=0,
            )
            return AskOutcome(result=result, meta=meta)

        context = build_context(chunks, max_chunks=self._max_context_chunks)
        system = load_prompt("answer_v2" if self._verifier is not None else "answer_v1")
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

        result = resolve_answer(reply.text, context.by_tag)
        if self._verifier is not None:
            result = await self._verifier.verify(result)
        meta = AskMeta(
            model=reply.model,
            latency_ms=_elapsed_ms(started),
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            prompt_hash=prompt_hash(system),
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
            chunks=len(chunks),
            claims=len(result.claims),
        )
        return AskOutcome(result=result, meta=meta)


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
