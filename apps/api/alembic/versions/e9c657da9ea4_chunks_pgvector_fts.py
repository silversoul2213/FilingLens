"""chunks pgvector fts

Revision ID: e9c657da9ea4
Revises: 91ac6665bae5
Create Date: 2026-07-09 17:05:48.018329

Adds the ``chunks`` retrieval table: a pgvector dense ``embedding`` plus a STORED
generated ``tsv`` for Postgres FTS, with an HNSW index on the vector and a GIN
index on the tsvector — the two legs the DB-backed HybridSearcher fuses.

``vector(384)`` is hardcoded (bge-small-en-v1.5's width) on purpose: a migration
is an immutable historical snapshot. The live model/dimension is pinned in
``common.Settings`` + ``ingestion.models.EMBEDDING_DIM`` (a guard test keeps those
two at 384); changing the width later means a NEW migration, never editing this
one.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import TSVECTOR

# revision identifiers, used by Alembic.
revision: str = "e9c657da9ea4"
down_revision: str | Sequence[str] | None = "91ac6665bae5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# bge-small-en-v1.5 output width — see module docstring. Must match the live
# ingestion.models.EMBEDDING_DIM at the time this migration was written.
_EMBEDDING_DIM = 384


def upgrade() -> None:
    """Create the pgvector extension and the chunks table with its indexes."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "chunks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chunk_id", sa.String(), nullable=False),
        sa.Column("filing_id", sa.Integer(), nullable=False),
        sa.Column("section_id", sa.Integer(), nullable=False),
        sa.Column("filing_accession", sa.String(), nullable=False),
        sa.Column("ticker", sa.String(), nullable=False),
        sa.Column("cik", sa.String(), nullable=False),
        sa.Column("form_type", sa.String(), nullable=False),
        sa.Column("fiscal_year", sa.Integer(), nullable=False),
        sa.Column("section_key", sa.String(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        # SECTION-relative offsets (contract §2/§6), NOT filing-relative.
        sa.Column("char_start", sa.Integer(), nullable=False),
        sa.Column("char_end", sa.Integer(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("embedding", Vector(_EMBEDDING_DIM), nullable=False),
        # Generated from ``text`` and kept in lockstep by Postgres (STORED).
        sa.Column(
            "tsv",
            TSVECTOR(),
            sa.Computed("to_tsvector('english', text)", persisted=True),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["filing_id"], ["filings.id"]),
        sa.ForeignKeyConstraint(["section_id"], ["sections.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chunk_id", name="uq_chunks_chunk_id"),
    )
    # HNSW over cosine distance for the dense leg (matches the `<=>` operator the
    # searcher orders by).
    op.create_index(
        "ix_chunks_embedding_hnsw",
        "chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64},
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    # GIN over the generated tsvector for the lexical (FTS) leg.
    op.create_index(
        "ix_chunks_tsv_gin",
        "chunks",
        ["tsv"],
        postgresql_using="gin",
    )


def downgrade() -> None:
    """Drop the chunks table + its indexes (child of filings/sections).

    The ``vector`` extension is left installed — harmless and possibly shared.
    """
    op.drop_index("ix_chunks_tsv_gin", table_name="chunks")
    op.drop_index("ix_chunks_embedding_hnsw", table_name="chunks")
    op.drop_table("chunks")
