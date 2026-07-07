"""The request-id middleware generates/echoes X-Request-ID and binds it."""

import uuid

import httpx
import structlog
from fastapi import FastAPI


def _add_ctx_route(app: FastAPI) -> None:
    @app.get("/_ctx")
    async def _ctx() -> dict[str, object]:
        # Expose the structlog contextvars so the test can assert the binding
        # (capture_logs would bypass merge_contextvars and hide request_id).
        return dict(structlog.contextvars.get_contextvars())


async def test_request_id_is_generated_and_echoed_when_absent(app: FastAPI) -> None:
    _add_ctx_route(app)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/_ctx")

    generated = resp.headers["x-request-id"]
    uuid.UUID(generated)  # parses → a real uuid was generated (value not hard-coded)
    assert resp.json()["request_id"] == generated


async def test_request_id_is_echoed_verbatim_when_supplied(app: FastAPI) -> None:
    _add_ctx_route(app)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/_ctx", headers={"X-Request-ID": "req-abc-123"})

    assert resp.headers["x-request-id"] == "req-abc-123"
    assert resp.json()["request_id"] == "req-abc-123"


async def test_request_id_ignores_absurd_inbound_value(app: FastAPI) -> None:
    _add_ctx_route(app)
    junk = "x" * 500  # over the length cap → ignored, a fresh uuid is generated

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/_ctx", headers={"X-Request-ID": junk})

    returned = resp.headers["x-request-id"]
    assert returned != junk
    uuid.UUID(returned)  # a real uuid was substituted for the untrusted value
