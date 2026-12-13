"""Record filing amendment metadata separately from indexed originals."""

import sqlalchemy as sa
from alembic import op

revision = "b74a9320ad11"
down_revision = "e9c657da9ea4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "filing_amendments",
        sa.Column("accession_number", sa.String(), primary_key=True),
        sa.Column("cik", sa.String(), nullable=False),
        sa.Column("ticker", sa.String(), nullable=False),
        sa.Column("form_type", sa.String(), nullable=False),
        sa.Column("filed_date", sa.Date(), nullable=False),
        sa.Column("period_end_date", sa.Date()),
        sa.Column("primary_doc_url", sa.String()),
    )


def downgrade() -> None:
    op.drop_table("filing_amendments")
