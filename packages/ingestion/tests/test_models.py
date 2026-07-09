"""The chunks.embedding vector width is pinned to the bge model's real dimension.

Offline guard: a model swap that changes the embedding width must not silently
diverge from the ``vector(N)`` column. These tests pin the two Python legs — the
``EMBEDDING_DIM`` model literal and ``Settings.embedding_dimension`` — and that
the column is sized to that literal. The migration's ``vector(384)`` is an
immutable snapshot pinned to the same value at write time; it is verified by
applying the migration (``\\d chunks``), not by these tests.
"""

from __future__ import annotations

from common.config import Settings
from ingestion.models import EMBEDDING_DIM, Chunk


def test_embedding_dim_matches_settings_default() -> None:
    settings = Settings(
        _env_file=None, database_url="postgresql+asyncpg://u:p@localhost:5432/db"
    )
    # bge-small-en-v1.5 is 384-d; the model literal and the settings default agree.
    assert EMBEDDING_DIM == 384
    assert settings.embedding_dimension == EMBEDDING_DIM


def test_chunks_embedding_column_declares_pinned_dim() -> None:
    embedding_type = Chunk.__table__.c.embedding.type
    # pgvector's Vector carries its width on ``.dim``; the column must be sized to
    # EMBEDDING_DIM, not left dimensionless (which HNSW cannot index).
    assert getattr(embedding_type, "dim", None) == EMBEDDING_DIM


def test_chunk_declares_span_and_fk_columns() -> None:
    # Presence check only: the span + FK columns exist so the round-trip smoke can
    # rebase chunk offsets to filing coordinates. Their SECTION-relative *semantics*
    # are a chunk-generation property, asserted by the backfill offset test (Part 5),
    # not something a schema shape test can verify.
    cols = Chunk.__table__.c
    assert {"char_start", "char_end", "section_id", "filing_id"} <= set(cols.keys())
