"""DB plumbing: engine build, the SELECT-1 checker, and lifespan wiring."""

from typing import cast

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from api.db import build_engine
from api.main import create_app
from api.repos.health import SqlDbHealthChecker
from common.config import get_settings


class _FakeSession:
    """Minimal async-context session whose execute optionally raises."""

    def __init__(self, *, fail: bool) -> None:
        self._fail = fail

    async def __aenter__(self) -> "_FakeSession":
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def execute(self, *args: object, **kwargs: object) -> object:
        if self._fail:
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))
        return object()


def _sessionmaker(*, fail: bool) -> async_sessionmaker[AsyncSession]:
    return cast("async_sessionmaker[AsyncSession]", lambda: _FakeSession(fail=fail))


async def test_sql_health_checker_reports_down_when_db_errors() -> None:
    checker = SqlDbHealthChecker(_sessionmaker(fail=True))
    assert await checker.ping() is False


async def test_sql_health_checker_reports_up_when_query_succeeds() -> None:
    checker = SqlDbHealthChecker(_sessionmaker(fail=False))
    assert await checker.ping() is True


async def test_build_engine_uses_asyncpg_driver() -> None:
    engine = build_engine("postgresql+asyncpg://u:p@localhost:5432/db")
    try:
        assert engine.url.drivername == "postgresql+asyncpg"
    finally:
        await engine.dispose()  # lazy engine — no connection was opened


async def test_lifespan_builds_and_disposes_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/db")
    get_settings.cache_clear()
    try:
        app = create_app()
        async with app.router.lifespan_context(app):
            # Engine is lazy, so entering the lifespan opens no socket.
            assert isinstance(app.state.sessionmaker, async_sessionmaker)
    finally:
        get_settings.cache_clear()
