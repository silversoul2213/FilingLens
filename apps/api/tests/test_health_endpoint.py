"""GET /health reports DB status as HTTP 200 with a total status body."""

from collections.abc import Callable

import httpx
import pytest


@pytest.mark.parametrize(
    ("db_up", "expected_status", "expected_db"),
    [(True, "ok", "up"), (False, "degraded", "down")],
)
async def test_health_endpoint_reports_db_status(
    client: httpx.AsyncClient,
    override_db_checker: Callable[..., None],
    db_up: bool,
    expected_status: str,
    expected_db: str,
) -> None:
    override_db_checker(up=db_up)

    resp = await client.get("/health")

    assert resp.status_code == 200
    assert resp.json() == {"status": expected_status, "db": expected_db}


async def test_health_reports_error_when_check_raises_unexpectedly(
    client: httpx.AsyncClient,
    override_db_checker: Callable[..., None],
) -> None:
    override_db_checker(raises=True)

    resp = await client.get("/health")

    # Total endpoint: an unexpected failure is still a 200 with status "error",
    # never a non-2xx (which the web would render as "unreachable").
    assert resp.status_code == 200
    assert resp.json() == {"status": "error", "db": "down"}
