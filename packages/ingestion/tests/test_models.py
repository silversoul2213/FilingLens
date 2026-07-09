"""The chunks.embedding vector width is pinned to the bge model's real dimension.

Offline guard: a model swap that changes the embedding width must not silently
diverge from the ``vector(N)`` column and its Alembic migration. All three — the
``EMBEDDING_DIM`` model literal, ``Settings.embedding_dimension``, and the
migration's ``vector(384)`` — are pinned to the same number on purpose.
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


def test_chunk_offsets_are_section_relative_span_columns() -> None:
    # char_start/char_end on a chunk are SECTION-relative (contract §2/§6); the
    # columns exist so the round-trip smoke can rebase them to filing offsets.
    cols = Chunk.__table__.c
    assert {"char_start", "char_end", "section_id", "filing_id"} <= set(cols.keys())
