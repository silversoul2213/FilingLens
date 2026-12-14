"""Data-access edge for /ask retrieval: the sync pipeline + threadpool adapter.

``DbHybridSearcher`` and the cross-encoder are synchronous by design (frozen
protocols). The whole retrieve→rerank pipeline is composed as ONE sync callable
and crossed onto a worker thread with a single ``run_in_threadpool`` hop; the
SQLAlchemy session is created and closed inside that thread and never crosses
threads — only the (thread-safe) factory does.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from common.retrieval_types import (
    HybridSearcher,
    Reranker,
    RetrievedChunk,
    SearchFilters,
)

SyncRetrievePipeline = Callable[[str, SearchFilters, int], list[RetrievedChunk]]
SessionFactory = Callable[[], AbstractContextManager[Session]]
MakeSearcher = Callable[[Session], HybridSearcher]
GetReranker = Callable[[], Reranker]


class ThreadpoolRetriever:
    """Async ``Retriever`` over a sync pipeline — one threadpool hop per call."""

    def __init__(self, pipeline: SyncRetrievePipeline) -> None:
        self._pipeline = pipeline

    async def retrieve(
        self, query: str, filters: SearchFilters, k: int
    ) -> list[RetrievedChunk]:
        return await run_in_threadpool(self._pipeline, query, filters, k)


def build_sync_pipeline(
    session_factory: SessionFactory,
    *,
    make_searcher: MakeSearcher,
    get_reranker: GetReranker | None,
    candidate_k: int,
    rerank_candidate_k: int | None = None,
) -> SyncRetrievePipeline:
    """Compose search + rerank as one sync callable for the worker thread.

    ``make_searcher``/``get_reranker`` are factories so everything heavy (lazy
    model loads included) happens inside the worker thread, never on the event
    loop. The session is scoped to the search alone; reranking runs after it
    closes.
    """

    def pipeline(query: str, filters: SearchFilters, k: int) -> list[RetrievedChunk]:
        with session_factory() as session:
            candidates = make_searcher(session).search(query, filters, candidate_k)
        if not candidates or get_reranker is None:
            return candidates[:k]
        rerank_input = (
            candidates[: max(k, rerank_candidate_k)]
            if rerank_candidate_k is not None
            else candidates
        )
        return get_reranker().rerank(query, rerank_input, k)

    return pipeline
