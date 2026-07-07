"""CORS on /health.

The web health badge fetches the API cross-origin (browser at :3100 -> API at :8000).
Without an ``Access-Control-Allow-Origin`` response header the browser blocks the read,
the fetch rejects, and the badge is stuck on "unreachable" (this is what the @live e2e
smoke catches). These pin the contract: an allowed web origin is echoed back; an unknown
origin is not (so the allow-list can never silently regress to "*").
"""

from collections.abc import Callable

import httpx


async def test_health_echoes_cors_header_for_the_web_origin(
    client: httpx.AsyncClient,
    override_db_checker: Callable[..., None],
) -> None:
    override_db_checker(up=True)

    resp = await client.get("/health", headers={"Origin": "http://localhost:3100"})

    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "http://localhost:3100"


async def test_health_omits_cors_header_for_an_unknown_origin(
    client: httpx.AsyncClient,
    override_db_checker: Callable[..., None],
) -> None:
    override_db_checker(up=True)

    resp = await client.get("/health", headers={"Origin": "http://evil.example"})

    assert resp.status_code == 200
    assert "access-control-allow-origin" not in resp.headers
