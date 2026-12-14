"""POST /ask HTTP contract: validation 422s, answered/abstained shapes, the
error envelope for model failures, and OpenAPI registration.

The service is stubbed behind ``get_answer_service`` — these tests specify the
HTTP boundary only.
"""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI

from agents.answer_types import AnswerResult, Citation, Claim
from api.deps import get_answer_service, get_retriever
from api.errors import ModelUnavailableError
from api.services.ask import AskMeta, AskOutcome
from common.config import Settings
from common.retrieval_types import RetrievedChunk, SearchFilters

_QUESTION = "What was Apple's revenue in fiscal 2023?"


def _citation() -> Citation:
    return Citation(
        chunk_id="0000320193-23-000106:item_7:3",
        filing_accession="0000320193-23-000106",
        section_key="item_7",
        chunk_index=3,
        char_start=0,
        char_end=47,
        quote="Net sales were $383,285 million in fiscal 2023.",
        ticker="AAPL",
        form_type="10-K",
        fiscal_year=2023,
        cik="0000320193",
    )


def _answered() -> AskOutcome:
    return AskOutcome(
        result=AnswerResult(
            status="answered",
            answer="Net sales were $383,285 million.",
            claims=(
                Claim(
                    text="Net sales were $383,285 million.",
                    citation_indexes=(0,),
                ),
            ),
            citations=(_citation(),),
            abstain_reason=None,
        ),
        meta=AskMeta(
            model="claude-haiku-4-5", latency_ms=42, input_tokens=7, output_tokens=13
        ),
    )


def _abstained() -> AskOutcome:
    return AskOutcome(
        result=AnswerResult(
            status="abstained",
            answer=None,
            claims=(),
            citations=(),
            abstain_reason="no_chunks",
        ),
        meta=AskMeta(model=None, latency_ms=5, input_tokens=None, output_tokens=None),
    )


class StubAnswerService:
    """Records calls; returns a canned outcome or raises a scripted error."""

    def __init__(
        self, outcome: AskOutcome | None = None, error: Exception | None = None
    ) -> None:
        self._outcome = outcome
        self._error = error
        self.calls: list[tuple[str, SearchFilters]] = []

    async def ask(self, question: str, filters: SearchFilters) -> AskOutcome:
        self.calls.append((question, filters))
        if self._error is not None:
            raise self._error
        assert self._outcome is not None
        return self._outcome


@pytest.fixture
def stub_service(app: FastAPI) -> StubAnswerService:
    stub = StubAnswerService(outcome=_answered())
    app.dependency_overrides[get_answer_service] = lambda: stub
    return stub


def _override(app: FastAPI, stub: StubAnswerService) -> None:
    app.dependency_overrides[get_answer_service] = lambda: stub


async def test_missing_question_returns_422(
    client: httpx.AsyncClient, stub_service: StubAnswerService
) -> None:
    resp = await client.post("/ask", json={})

    assert resp.status_code == 422
    assert stub_service.calls == []


async def test_blank_question_returns_422(
    client: httpx.AsyncClient, stub_service: StubAnswerService
) -> None:
    resp = await client.post("/ask", json={"question": "   "})

    assert resp.status_code == 422


async def test_question_over_max_length_returns_422(
    client: httpx.AsyncClient, stub_service: StubAnswerService
) -> None:
    resp = await client.post("/ask", json={"question": "x" * 2001})

    assert resp.status_code == 422


async def test_extra_request_field_returns_422(
    client: httpx.AsyncClient, stub_service: StubAnswerService
) -> None:
    resp = await client.post("/ask", json={"question": _QUESTION, "prompt": "injected"})

    assert resp.status_code == 422


async def test_unknown_filter_field_returns_422(
    client: httpx.AsyncClient, stub_service: StubAnswerService
) -> None:
    resp = await client.post(
        "/ask", json={"question": _QUESTION, "filters": {"year": 2023}}
    )

    assert resp.status_code == 422


async def test_answered_response_matches_documented_shape(
    client: httpx.AsyncClient, stub_service: StubAnswerService
) -> None:
    resp = await client.post("/ask", json={"question": _QUESTION})

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "answered"
    assert body["answer"] == "Net sales were $383,285 million."
    assert body["abstain_reason"] is None
    (claim,) = body["claims"]
    assert claim["text"] == "Net sales were $383,285 million."
    assert all(0 <= i < len(body["citations"]) for i in claim["citation_indexes"])
    (citation,) = body["citations"]
    assert citation == {
        "chunk_id": "0000320193-23-000106:item_7:3",
        "accession": "0000320193-23-000106",
        "section_key": "item_7",
        "chunk_index": 3,
        "char_start": 0,
        "char_end": 47,
        "quote": "Net sales were $383,285 million in fiscal 2023.",
        "ticker": "AAPL",
        "form_type": "10-K",
        "fiscal_year": 2023,
        "cik": "0000320193",
    }
    assert body["meta"] == {
        "model": "claude-haiku-4-5",
        "latency_ms": 42,
        "input_tokens": 7,
        "output_tokens": 13,
        "cost_usd": None,
    }


async def test_service_receives_question_and_mapped_filters(
    client: httpx.AsyncClient, stub_service: StubAnswerService
) -> None:
    await client.post(
        "/ask",
        json={
            "question": _QUESTION,
            "filters": {"ticker": "AAPL", "fiscal_year": 2023},
        },
    )

    assert stub_service.calls == [
        (_QUESTION, SearchFilters(ticker="AAPL", fiscal_year=2023))
    ]


async def test_abstained_response_is_200_with_reason_and_empty_citations(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    _override(app, StubAnswerService(outcome=_abstained()))

    resp = await client.post("/ask", json={"question": _QUESTION})

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "abstained"
    assert body["answer"] is None
    assert body["abstain_reason"] == "no_chunks"
    assert body["claims"] == []
    assert body["citations"] == []
    assert body["meta"]["model"] is None


async def test_model_unavailable_maps_to_error_envelope(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    _override(
        app, StubAnswerService(error=ModelUnavailableError("model not configured"))
    )

    resp = await client.post("/ask", json={"question": _QUESTION})

    assert resp.status_code == 503
    body = resp.json()
    assert body["error"]["code"] == "answer_model_unavailable"
    assert body["error"]["request_id"]
    assert resp.headers["x-request-id"] == body["error"]["request_id"]


def test_openapi_registers_the_ask_contract(app: FastAPI) -> None:
    schema = app.openapi()

    post = schema["paths"]["/ask"]["post"]
    ok_schema = post["responses"]["200"]["content"]["application/json"]["schema"]
    assert ok_schema["$ref"].endswith("AskResponse")
    assert "AskResponse" in schema["components"]["schemas"]


class _NullRetriever:
    """Never reached: get_answer_model fails closed before any retrieval."""

    async def retrieve(
        self, query: str, filters: SearchFilters, k: int
    ) -> list[RetrievedChunk]:
        raise AssertionError("retrieval must not run when the model key is missing")


async def test_keyless_ask_fails_closed_with_503_envelope(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The real provider chain minus the DB: get_answer_model is NOT overridden,
    # so this exercises the advertised default — /ask returns the 503 envelope
    # until ANTHROPIC_API_KEY is configured (and an AppError raised inside a
    # dependency still reaches the envelope handler).
    keyless = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://u:p@localhost:5432/db",
        anthropic_api_key=None,
    )
    monkeypatch.setattr("api.deps.get_settings", lambda: keyless)
    app.dependency_overrides[get_retriever] = lambda: _NullRetriever()

    resp = await client.post("/ask", json={"question": _QUESTION})

    assert resp.status_code == 503
    body = resp.json()
    assert body["error"]["code"] == "answer_model_unavailable"
    assert body["error"]["request_id"]


async def test_ask_stream_sends_a_heartbeat_then_the_same_result(
    client: httpx.AsyncClient, stub_service: StubAnswerService
) -> None:
    import json

    response = await client.post("/ask/stream", json={"question": _QUESTION})
    expected = await client.post("/ask", json={"question": _QUESTION})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    heartbeat, result = response.text.strip().split("\n\n")
    assert heartbeat.startswith(":")
    event, data = result.splitlines()
    assert event == "event: result"
    assert json.loads(data.removeprefix("data: ")) == expected.json()


async def test_ask_stream_reports_model_failure_without_sending_a_result(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    _override(
        app, StubAnswerService(error=ModelUnavailableError("model not configured"))
    )

    response = await client.post("/ask/stream", json={"question": _QUESTION})

    assert response.status_code == 200
    assert "event: error" in response.text
    assert '"code":"answer_model_unavailable"' in response.text
    assert "event: result" not in response.text
