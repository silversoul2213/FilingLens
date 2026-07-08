"""Shared retrieval test fixtures.

Loads the hand-authored fixture chunk corpus (``fixtures/chunks.jsonl``, the
``CONTRACT_DAY1.md`` §5 shape) into ``Chunk`` instances so every retrieval unit
test runs offline against the frozen ``common.retrieval_types.Chunk`` contract —
no database, no embedder model.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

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
