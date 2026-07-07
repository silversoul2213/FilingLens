"""Typed domain errors and unhandled exceptions map to the error envelope."""

import httpx
from fastapi import FastAPI

from api.errors import NotFoundError


async def test_app_error_maps_to_error_envelope(app: FastAPI) -> None:
    @app.get("/_domain_error")
    async def _boom() -> None:
        raise NotFoundError("filing 000-1 not found")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/_domain_error")

    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["message"] == "filing 000-1 not found"
    assert body["error"]["request_id"]  # populated from the request-id middleware


async def test_unhandled_exception_returns_generic_500_without_leak(
    app: FastAPI,
) -> None:
    secret = "postgresql://user:supersecret@db/prod"

    @app.get("/_kaboom")
    async def _kaboom() -> None:
        raise ValueError(secret)

    # raise_app_exceptions=False: Starlette's ServerErrorMiddleware re-raises after
    # producing the 500, so the default (True) would throw into the test instead.
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/_kaboom")

    assert resp.status_code == 500
    body = resp.json()
    assert body["error"]["code"] == "internal_error"
    assert body["error"]["message"] == "Internal Server Error"
    assert "supersecret" not in resp.text  # never leak internals
