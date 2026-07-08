"""Shared ingestion test fixtures, including an integration DB session.

``db_session`` binds an ``AsyncSession`` to a connection-level transaction and
rolls it back on teardown (``join_transaction_mode="create_savepoint"``), so
integration tests exercise the REAL migrated schema without persisting anything —
dev data in the shared ``filinglens`` database is left untouched even though a
session ``commit()`` inside the code under test lands on a savepoint that the
outer rollback discards.
"""

from __future__ import annotations

import socket
from collections.abc import AsyncIterator
from urllib.parse import urlsplit

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from common.config import Settings


@pytest.fixture(scope="session")
def require_db() -> None:
    """Skip (not fail) integration tests when Postgres isn't configured/reachable."""
    try:
        dsn = Settings().database_url
    except ValidationError:
        pytest.skip("DATABASE_URL unset — integration test skipped")
    parts = urlsplit(dsn)
    host, port = parts.hostname or "localhost", parts.port or 5432
    try:
        with socket.create_connection((host, port), timeout=0.5):
            pass
    except OSError:
        pytest.skip(f"Postgres unreachable at {host}:{port} — run `make dev`")


@pytest.fixture
async def db_session(require_db: None) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(Settings().database_url, pool_pre_ping=True)
    connection = await engine.connect()
    transaction = await connection.begin()
    session = AsyncSession(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        await session.close()
        await transaction.rollback()
        await connection.close()
        await engine.dispose()
