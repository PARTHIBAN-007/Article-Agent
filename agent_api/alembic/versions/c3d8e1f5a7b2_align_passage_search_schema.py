"""align passage search schema

Revision ID: c3d8e1f5a7b2
Revises: b2a7c9d1e4f6
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c3d8e1f5a7b2"
down_revision: Union[str, Sequence[str], None] = "b2a7c9d1e4f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("passages", sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True))
    op.add_column("passages", sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True))
    op.add_column("passages", sa.Column("tsv", postgresql.TSVECTOR(), nullable=True))

    op.execute("UPDATE passages SET valid_from = now() WHERE valid_from IS NULL")
    op.execute("UPDATE passages SET tsv = to_tsvector('english', text)")

    op.alter_column("passages", "valid_from", existing_type=sa.DateTime(timezone=True), nullable=False)
    op.create_index("ix_passages_tsv", "passages", ["tsv"], unique=False, postgresql_using="gin")


def downgrade() -> None:
    op.drop_index("ix_passages_tsv", table_name="passages", postgresql_using="gin")
    op.drop_column("passages", "tsv")
    op.drop_column("passages", "valid_to")
    op.drop_column("passages", "valid_from")
