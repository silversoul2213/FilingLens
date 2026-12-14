"""AnswerService + ThreadpoolRetriever: offloaded sync retrieval, cited
synthesis, abstain rules, and log hygiene.

The sync searcher/reranker must run off the event-loop thread (one threadpool
hop for both), the model is never called when retrieval is empty, and the
user's question never appears in info-level logs.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from decimal import Decimal
from types import TracebackType
from typing import cast

import pytest
from sqlalchemy.orm import Session
from structlog.testing import capture_logs

from agents.synthesizer import AnswerModelConfigError, AnswerModelUpstreamError
from agents.testing import ScriptedAnswerModel
from api.errors import ModelUnavailableError, UpstreamModelError
from api.repos.retrieval import ThreadpoolRetriever, build_sync_pipeline
from api.services.ask import AnswerService
from common.retrieval_types import Chunk, RetrievedChunk, SearchFilters

AAPL_TAG = "0000320193-23-000106:item_7:3"
NVDA_TAG = "0001045810-26-000021:item_15:12"


def _rc(
    *,
    accession: str = "0000320193-23-000106",
    ticker: str = "AAPL",
    section_key: str = "item_7",
    chunk_index: int = 3,
    fiscal_year: int = 2023,
    text: str = "Net sales were $383,285 million in fiscal 2023.",
    score: float = 1.0,
) -> RetrievedChunk:
    return RetrievedChunk(
        chunk=Chunk(
            chunk_id=f"{accession}:{section_key}:{chunk_index}",
            filing_accession=accession,
            ticker=ticker,
            cik="0000320193",
            form_type="10-K",
            fiscal_year=fiscal_year,
            section_key=section_key,
            chunk_index=chunk_index,
            text=text,
            char_start=0,
            char_end=len(text),
            token_count=len(text.split()),
        ),
        score=score,
    )


def _nvda_rc() -> RetrievedChunk:
    return _rc(
        accession="0001045810-26-000021",
        ticker="NVDA",
        section_key="item_15",
        chunk_index=12,
        fiscal_year=2026,
        text="Revenue was $215,938 million for fiscal year 2026.",
        score=0.7,
    )


class ThreadRecordingSearcher:
    """HybridSearcher fake that records the thread its search ran on."""

    def __init__(self, results: list[RetrievedChunk]) -> None:
        self.results = results
        self.thread_id: int | None = None
        self.calls: list[tuple[str, SearchFilters, int]] = []

    def search(
        self, query: str, filters: SearchFilters, k: int
    ) -> list[RetrievedChunk]:
        self.thread_id = threading.get_ident()
        self.calls.append((query, filters, k))
        return list(self.results)


class ThreadRecordingReranker:
    """Reranker fake that records the thread its rerank ran on."""

    def __init__(self) -> None:
        self.thread_id: int | None = None
        self.calls: list[tuple[str, int]] = []

    def rerank(
        self, query: str, chunks: Sequence[RetrievedChunk], top_k: int
    ) -> list[RetrievedChunk]:
        self.thread_id = threading.get_ident()
        self.calls.append((query, top_k))
        return list(chunks)[:top_k]


class RecordingSessionFactory:
    """sessionmaker stand-in recording where its session lives and dies."""

    def __init__(self) -> None:
        self.enter_thread: int | None = None
        self.exited = False

    def __call__(self) -> RecordingSessionFactory:
        return self

    def __enter__(self) -> Session:
        self.enter_thread = threading.get_ident()
        return cast("Session", object())

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.exited = True


class FakeRetriever:
    """Async Retriever fake — no threadpool, canned results."""

    def __init__(self, results: list[RetrievedChunk]) -> None:
        self.results = results
        self.calls: list[tuple[str, SearchFilters, int]] = []

    async def retrieve(
        self, query: str, filters: SearchFilters, k: int
    ) -> list[RetrievedChunk]:
        self.calls.append((query, filters, k))
        return list(self.results)[:k]


def _pipeline_retriever(
    searcher: ThreadRecordingSearcher,
    reranker: ThreadRecordingReranker,
    session_factory: RecordingSessionFactory,
) -> ThreadpoolRetriever:
    pipeline = build_sync_pipeline(
        session_factory,
        make_searcher=lambda session: searcher,
        get_reranker=lambda: reranker,
        candidate_k=50,
    )
    return ThreadpoolRetriever(pipeline)


def _service(retriever: FakeRetriever, model: ScriptedAnswerModel) -> AnswerService:
    return AnswerService(retriever, model, top_k=8, max_context_chunks=8)


# --- ThreadpoolRetriever + build_sync_pipeline ---------------------------------


async def test_sync_search_runs_off_the_event_loop_thread() -> None:
    searcher = ThreadRecordingSearcher([_rc()])
    retriever = _pipeline_retriever(
        searcher, ThreadRecordingReranker(), RecordingSessionFactory()
    )

    await retriever.retrieve("q", SearchFilters(), 8)

    assert searcher.thread_id is not None
    assert searcher.thread_id != threading.get_ident()  # not awaited on the loop


async def test_search_and_rerank_run_on_the_same_worker_thread() -> None:
    # NOTE: this pins co-location, not hop count — anyio reuses idle worker
    # threads, so a two-hop pipeline could land on the same thread. The
    # off-loop guarantee is carried by the test above.
    searcher = ThreadRecordingSearcher([_rc()])
    reranker = ThreadRecordingReranker()

    await _pipeline_retriever(searcher, reranker, RecordingSessionFactory()).retrieve(
        "q", SearchFilters(), 8
    )

    assert searcher.thread_id is not None
    assert searcher.thread_id == reranker.thread_id


async def test_session_opens_and_closes_on_the_worker_thread() -> None:
    searcher = ThreadRecordingSearcher([_rc()])
    session_factory = RecordingSessionFactory()

    await _pipeline_retriever(
        searcher, ThreadRecordingReranker(), session_factory
    ).retrieve("q", SearchFilters(), 8)

    assert session_factory.enter_thread == searcher.thread_id
    assert session_factory.exited


async def test_searcher_gets_candidate_k_and_reranker_the_final_k() -> None:
    searcher = ThreadRecordingSearcher([_rc()])
    reranker = ThreadRecordingReranker()

    await _pipeline_retriever(searcher, reranker, RecordingSessionFactory()).retrieve(
        "q", SearchFilters(), 8
    )

    assert searcher.calls == [("q", SearchFilters(), 50)]
    assert reranker.calls == [("q", 8)]


async def test_pipeline_can_return_ranked_hybrid_results_without_reranking() -> None:
    chunks = [_rc(), _rc()]
    searcher = ThreadRecordingSearcher(chunks)
    pipeline = build_sync_pipeline(
        RecordingSessionFactory(),
        make_searcher=lambda session: searcher,
        get_reranker=None,
        candidate_k=50,
    )

    result = await ThreadpoolRetriever(pipeline).retrieve("q", SearchFilters(), 1)

    assert result == chunks[:1]
    assert result[0] is chunks[0]


async def test_empty_search_skips_reranking_and_returns_empty() -> None:
    searcher = ThreadRecordingSearcher([])
    reranker = ThreadRecordingReranker()

    result = await _pipeline_retriever(
        searcher, reranker, RecordingSessionFactory()
    ).retrieve("q", SearchFilters(), 8)

    assert result == []
    assert reranker.thread_id is None  # never invoked


# --- AnswerService --------------------------------------------------------------


async def test_answer_model_receives_context_built_from_reranked_chunks() -> None:
    model = ScriptedAnswerModel(f"Net sales were $383,285 million. [{AAPL_TAG}]")
    retriever = FakeRetriever([_rc(), _nvda_rc()])

    await _service(retriever, model).ask("What was revenue?", SearchFilters())

    (system, user) = model.calls[0]
    assert "INSUFFICIENT_EVIDENCE" in system  # the answer_v1 prompt was loaded
    assert user.index(f"[{AAPL_TAG}]") < user.index(f"[{NVDA_TAG}]")  # rank order
    assert user.rstrip().endswith("Question: What was revenue?")


async def test_service_passes_filters_and_top_k_to_the_retriever() -> None:
    retriever = FakeRetriever([_rc()])
    filters = SearchFilters(ticker="AAPL", fiscal_year=2023)

    await _service(retriever, ScriptedAnswerModel("INSUFFICIENT_EVIDENCE")).ask(
        "q?", filters
    )

    assert retriever.calls == [("q?", filters, 8)]


async def test_valid_cited_reply_yields_answered_result_with_resolved_citation() -> (
    None
):
    cited = _rc()
    model = ScriptedAnswerModel(f"Net sales were $383,285 million. [{AAPL_TAG}]")

    outcome = await _service(FakeRetriever([cited]), model).ask(
        "What was revenue?", SearchFilters()
    )

    assert outcome.meta.cost_usd == Decimal("0.000072")  # 7 input and 13 output
    assert outcome.result.status == "answered"
    assert outcome.result.answer == "Net sales were $383,285 million."
    citation = outcome.result.citations[0]
    assert citation.filing_accession == cited.chunk.filing_accession
    assert citation.quote == cited.chunk.text
    assert (citation.char_start, citation.char_end) == (
        cited.chunk.char_start,
        cited.chunk.char_end,
    )


async def test_zero_retrieved_chunks_abstains_without_calling_the_model() -> None:
    model = ScriptedAnswerModel("should never be generated")

    outcome = await _service(FakeRetriever([]), model).ask("q?", SearchFilters())

    assert outcome.result.status == "abstained"
    assert outcome.result.abstain_reason == "no_chunks"
    assert model.calls == []


async def test_sentinel_reply_abstains_with_insufficient_evidence_reason() -> None:
    model = ScriptedAnswerModel("INSUFFICIENT_EVIDENCE")

    outcome = await _service(FakeRetriever([_rc()]), model).ask("q?", SearchFilters())

    assert outcome.result.status == "abstained"
    assert outcome.result.abstain_reason == "insufficient_evidence"


async def test_reply_citing_only_unknown_tags_abstains() -> None:
    model = ScriptedAnswerModel("Revenue was huge. [9999999999-99-999999:item_8:0]")

    outcome = await _service(FakeRetriever([_rc()]), model).ask("q?", SearchFilters())

    assert outcome.result.status == "abstained"
    assert outcome.result.abstain_reason == "no_supported_claims"


async def test_meta_reports_model_and_exact_token_counts_from_the_reply() -> None:
    model = ScriptedAnswerModel(
        f"Net sales were $383,285 million. [{AAPL_TAG}]",
        input_tokens=7,
        output_tokens=13,
    )

    outcome = await _service(FakeRetriever([_rc()]), model).ask("q?", SearchFilters())

    assert outcome.meta.model == "claude-haiku-4-5"
    assert outcome.meta.input_tokens == 7
    assert outcome.meta.output_tokens == 13
    assert isinstance(outcome.meta.latency_ms, int)
    assert outcome.meta.latency_ms >= 0


async def test_abstain_before_model_call_carries_no_model_meta() -> None:
    outcome = await _service(FakeRetriever([]), ScriptedAnswerModel("unused")).ask(
        "q?", SearchFilters()
    )

    assert outcome.meta.model is None
    assert outcome.meta.input_tokens is None
    assert outcome.meta.output_tokens is None
    assert isinstance(outcome.meta.latency_ms, int)


async def test_config_error_maps_to_model_unavailable() -> None:
    model = ScriptedAnswerModel("", error=AnswerModelConfigError("bad key"))

    with pytest.raises(ModelUnavailableError):
        await _service(FakeRetriever([_rc()]), model).ask("q?", SearchFilters())


async def test_upstream_error_maps_to_upstream_model_error() -> None:
    model = ScriptedAnswerModel("", error=AnswerModelUpstreamError("overloaded"))

    with pytest.raises(UpstreamModelError):
        await _service(FakeRetriever([_rc()]), model).ask("q?", SearchFilters())


async def test_question_text_is_never_logged_at_info() -> None:
    question = "SENTINEL-QUESTION-73f9d2 what was revenue?"
    model = ScriptedAnswerModel(f"Net sales were $383,285 million. [{AAPL_TAG}]")

    with capture_logs() as logs:
        await _service(FakeRetriever([_rc()]), model).ask(question, SearchFilters())

    assert logs, "the service must log the outcome"
    assert all(question not in str(entry) for entry in logs)
    assert any(entry.get("output_tokens") == 13 for entry in logs)


async def test_answer_service_uses_verified_result_before_responding() -> None:
    from agents.answer_types import AnswerResult
    from agents.question import QuestionScope

    class RejectingVerifier:
        async def verify(
            self, result: AnswerResult, scope: QuestionScope
        ) -> AnswerResult:
            assert result.status == "answered"
            return AnswerResult("abstained", None, (), (), "verification_failed")

    service = AnswerService(
        FakeRetriever([_rc()]),
        ScriptedAnswerModel(
            f"AAPL revenue in FY2023 was $383,285 million. [{AAPL_TAG}]"
        ),
        top_k=8,
        max_context_chunks=8,
        verifier=RejectingVerifier(),
    )

    outcome = await service.ask("What was Apple's revenue in FY2023?", SearchFilters())

    assert outcome.result.status == "abstained"
    assert outcome.result.abstain_reason == "verification_failed"
    assert outcome.result.citations == ()
