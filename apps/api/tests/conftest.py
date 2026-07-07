"""Shared fixtures for the API test suite.

Unit tests are offline: they override ``get_db_checker`` with a fake, so no
engine or lifespan is needed. The one integration test uses ``require_db`` to
skip cleanly when Postgres is unreachable.
"""

import socket
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from api.deps import get_db_checker
from api.main import create_app
from common.config import Settings


@dataclass
class FakeDbHealthChecker:
    """Seam fake implementing the ``DbHealthChecker`` protocol — no DB, no I/O."""

    up: bool = True
    raises: bool = False

    async def ping(self) -> bool:
        if self.raises:
            raise RuntimeError("simulated unexpected failure")
        return self.up


@pytest.fixture
def app() -> FastAPI:
    # Fresh app per test → dependency_overrides can never leak across tests.
    return create_app()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    # ASGITransport does NOT run the lifespan → no real engine is built.
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def override_db_checker(app: FastAPI) -> Callable[..., None]:
    """Point ``get_db_checker`` at a fake with the requested up/raises state."""

    def _override(*, up: bool = True, raises: bool = False) -> None:
        app.dependency_overrides[get_db_checker] = lambda: FakeDbHealthChecker(
            up=up, raises=raises
        )

    return _override


@pytest.fixture(scope="session")
def require_db() -> None:
    """Skip the test unless a real Postgres (resolved like the app) is reachable."""
    try:
        dsn = Settings().database_url  # reads env + .env, exactly like the app
    except ValidationError:
        pytest.skip("DATABASE_URL unset — integration test skipped")
    parts = urlsplit(dsn)
    host, port = parts.hostname or "localhost", parts.port or 5432
    try:
        with socket.create_connection((host, port), timeout=0.5):
            pass
    except OSError:
        pytest.skip(f"Postgres unreachable at {host}:{port} — run `make dev`")
