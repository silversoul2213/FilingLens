"""Index exact retrieval scopes and chunk parent foreign keys."""

from alembic import op

revision = "f18ba3e41cc2"
down_revision = "b74a9320ad11"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_chunks_filing_scope",
        "chunks",
        ["ticker", "fiscal_year", "form_type", "section_key"],
    )
    op.create_index("ix_chunks_filing_id", "chunks", ["filing_id"])
    op.create_index("ix_chunks_section_id", "chunks", ["section_id"])


def downgrade() -> None:
    op.drop_index("ix_chunks_section_id", table_name="chunks")
    op.drop_index("ix_chunks_filing_id", table_name="chunks")
    op.drop_index("ix_chunks_filing_scope", table_name="chunks")
