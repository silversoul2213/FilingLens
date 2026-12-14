"""FastAPI dependency providers (composition root).

Keeps routers free of repo/SQLAlchemy wiring and repos free of FastAPI: this is
the one place that assembles concrete repos/adapters from app-scoped factories
and hands them back typed as their protocols.

Heavy retrieval models (bge embedder, cross-encoder) are process-wide lazy
singletons loaded on FIRST use — and first use happens inside the threadpool
pipeline on a worker thread, never on the event loop and never at import time
(unit tests must run without sentence-transformers installed).
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Session, sessionmaker

from agents.synthesizer import AnswerModel, AnthropicAnswerModel
from agents.verification import ClaimVerifier
from api.db import get_sessionmaker, get_sync_sessionmaker
from api.errors import ModelUnavailableError
from api.repos.facts import SqlFactReader
from api.repos.health import SqlDbHealthChecker
from api.repos.retrieval import ThreadpoolRetriever, build_sync_pipeline
from api.repos.sections import SqlSectionReader
from api.services.ask import AnswerService, Retriever
from api.services.health import DbHealthChecker
from common.config import get_settings
from common.retrieval_types import Embedder, HybridSearcher, Reranker


def get_db_checker(
    sessionmaker: Annotated[
        async_sessionmaker[AsyncSession], Depends(get_sessionmaker)
    ],
) -> DbHealthChecker:
    return SqlDbHealthChecker(sessionmaker)


def get_section_reader(
    sessionmaker: Annotated[
        async_sessionmaker[AsyncSession], Depends(get_sessionmaker)
    ],
) -> SqlSectionReader:
    return SqlSectionReader(sessionmaker)


# --- /ask wiring -----------------------------------------------------------------

_MODELS_LOCK = threading.Lock()


@lru_cache
def _load_embedder() -> Embedder:
    # Deferred import: retrieval.bge only pulls sentence-transformers inside
    # from_settings (the `models` dependency group; live path only).
    from retrieval.bge import BgeEmbedder

    return BgeEmbedder.from_settings(get_settings())


@lru_cache
def _load_reranker() -> Reranker:
    from retrieval.reranker import CrossEncoderReranker, cross_encoder_scorer

    settings = get_settings()
    return CrossEncoderReranker(
        cross_encoder_scorer(
            settings.reranker_model, max_length=settings.reranker_max_length
        )
    )


def _embedder() -> Embedder:
    with _MODELS_LOCK:  # serialize the one-time load; cached hits are instant
        return _load_embedder()


def _reranker() -> Reranker:
    with _MODELS_LOCK:
        return _load_reranker()


def get_embedder_factory() -> Callable[[], Embedder]:
    return _embedder


def get_retriever(
    sync_sm: Annotated[sessionmaker[Session], Depends(get_sync_sessionmaker)],
) -> Retriever:
    settings = get_settings()

    def make_searcher(session: Session) -> HybridSearcher:
        from retrieval.db_search import DbHybridSearcher

        # Runs inside the worker thread: the lazy model load blocks a worker,
        # never the event loop.
        return DbHybridSearcher(
            session, _embedder(), candidate_k=settings.answer_candidate_k
        )

    return ThreadpoolRetriever(
        build_sync_pipeline(
            sync_sm,
            make_searcher=make_searcher,
            get_reranker=_reranker if settings.answer_rerank_enabled else None,
            candidate_k=settings.answer_candidate_k,
            rerank_candidate_k=settings.answer_rerank_candidate_k,
        )
    )


@lru_cache
def _anthropic_model(api_key: str, model: str, max_tokens: int) -> AnthropicAnswerModel:
    import anthropic

    return AnthropicAnswerModel(
        anthropic.AsyncAnthropic(api_key=api_key), model=model, max_tokens=max_tokens
    )


def get_answer_model() -> AnswerModel:
    settings = get_settings()
    if settings.anthropic_api_key is None:
        # Fail closed on /ask only — the rest of the API stays keyless.
        raise ModelUnavailableError("ANTHROPIC_API_KEY is not configured")
    return _anthropic_model(
        settings.anthropic_api_key.get_secret_value(),
        settings.answer_model,
        settings.answer_max_tokens,
    )


def get_fact_reader(
    session_factory: Annotated[
        async_sessionmaker[AsyncSession], Depends(get_sessionmaker)
    ],
) -> SqlFactReader:
    return SqlFactReader(session_factory)


def get_answer_service(
    retriever: Annotated[Retriever, Depends(get_retriever)],
    model: Annotated[AnswerModel, Depends(get_answer_model)],
    facts: Annotated[SqlFactReader, Depends(get_fact_reader)],
) -> AnswerService:
    settings = get_settings()
    return AnswerService(
        retriever,
        model,
        top_k=settings.answer_top_k,
        max_context_chunks=settings.answer_max_context_chunks,
        verifier=ClaimVerifier(facts),
        table_reader=facts,
    )
