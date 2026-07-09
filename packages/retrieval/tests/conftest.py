"""Shared retrieval test fixtures.

Loads the hand-authored fixture chunk corpus (``fixtures/chunks.jsonl``, the
``CONTRACT_DAY1.md`` §5 shape) into ``Chunk`` instances so every retrieval unit
test runs offline against the frozen ``common.retrieval_types.Chunk`` contract —
no database, no embedder model.

``sync_db_session`` (integration only) binds a SYNCHRONOUS SQLAlchemy session to
a connection-level transaction rolled back on teardown, mirroring ingestion's
async ``db_session``. The DB-backed searcher is synchronous by design (frozen
sync protocol), so its integration test needs a sync session; the shared dev
``filinglens`` data is left untouched (the outer rollback discards the savepoint).
"""

from __future__ import annotations

import json
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from common.config import Settings
from common.retrieval_types import Chunk

FIXTURES_DIR = Path(__file__).parent / "fixtures"
CHUNKS_PATH = FIXTURES_DIR / "chunks.jsonl"


def load_chunk_rows() -> list[dict[str, Any]]:
    """Return the raw JSON objects from the fixture corpus, one per line."""
    text = CHUNKS_PATH.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def load_chunks() -> list[Chunk]:
    """Materialize the fixture corpus as ``Chunk`` instances."""
    return [Chunk(**row) for row in load_chunk_rows()]


@pytest.fixture
def chunk_rows() -> list[dict[str, Any]]:
    """The raw fixture rows (dicts), for tests that inspect on-disk shape."""
    return load_chunk_rows()


@pytest.fixture
def chunks() -> list[Chunk]:
    """The fixture corpus as ``Chunk`` instances — the common test seed."""
    return load_chunks()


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
def sync_db_session(require_db: None) -> Iterator[Session]:
    # Swap the async driver for the sync psycopg one; the searcher is synchronous.
    dsn = make_url(Settings().database_url).set(drivername="postgresql+psycopg")
    engine = create_engine(dsn, pool_pre_ping=True)
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
        engine.dispose()
