"""Integration: /health against a real Postgres (needs `make dev`)."""

import httpx
import pytest

from api.main import create_app


@pytest.mark.integration
async def test_health_reports_db_up_against_real_postgres(require_db: None) -> None:
    app = create_app()
    # Run the real lifespan so a real engine + SELECT 1 round-trip happens.
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.get("/health")

    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "db": "up"}
