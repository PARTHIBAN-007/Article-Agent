"""align article ingestion schema

Revision ID: b2a7c9d1e4f6
Revises: 4b0f5b729f0e
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b2a7c9d1e4f6"
down_revision: Union[str, Sequence[str], None] = "4b0f5b729f0e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("articles", sa.Column("url", sa.String(), nullable=True))
    op.add_column("articles", sa.Column("title", sa.String(length=255), nullable=True))

    op.execute("UPDATE articles SET url = canonical_id WHERE url IS NULL")
    op.execute("UPDATE articles SET title = canonical_id WHERE title IS NULL")

    op.alter_column("articles", "url", existing_type=sa.String(), nullable=False)
    op.alter_column("articles", "title", existing_type=sa.String(length=255), nullable=False)
    op.alter_column("articles", "author", existing_type=sa.String(length=255), nullable=True)
    op.alter_column("articles", "content", new_column_name="text", existing_type=sa.Text())


def downgrade() -> None:
    op.alter_column("articles", "author", existing_type=sa.String(length=255), nullable=False)
    op.alter_column("articles", "text", new_column_name="content", existing_type=sa.Text())
    op.drop_column("articles", "title")
    op.drop_column("articles", "url")
