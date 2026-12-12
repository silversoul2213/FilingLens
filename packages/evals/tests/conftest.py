"""Shared evals test fixtures.

``require_db`` mirrors the ingestion/api convention: integration tests skip
(not fail) when Postgres isn't configured or reachable. Evals never writes to
the database — the corpus check is a read-only SELECT.
"""

from __future__ import annotations

import socket
from urllib.parse import urlsplit

import pytest
from pydantic import ValidationError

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
