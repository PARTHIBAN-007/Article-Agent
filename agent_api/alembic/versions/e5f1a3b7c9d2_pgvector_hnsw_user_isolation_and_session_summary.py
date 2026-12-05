"""pgvector hnsw user isolation and session summary

Revision ID: e5f1a3b7c9d2
Revises: d4e9f2a1b8c3
Create Date: 2026-12-05
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "e5f1a3b7c9d2"
down_revision: Union[str, Sequence[str], None] = "d4e9f2a1b8c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Enable pgvector and convert passages.embedding to vector(1024) + HNSW index.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(
        "ALTER TABLE passages "
        "ALTER COLUMN embedding TYPE vector(1024) "
        "USING embedding::vector(1024)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_passages_embedding_hnsw "
        "ON passages USING hnsw (embedding vector_cosine_ops)"
    )

    # 2. Scope publications by user_id.
    op.add_column("publications", sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.execute(
        "UPDATE publications "
        "SET user_id = (SELECT id FROM users ORDER BY created_at ASC LIMIT 1) "
        "WHERE user_id IS NULL"
    )
    op.alter_column("publications", "user_id", nullable=False)
    op.create_foreign_key(
        "fk_publications_user_id",
        "publications",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_publications_user_id", "publications", ["user_id"])

    # 3. Scope articles by user_id and replace global canonical_id uniqueness with (user_id, canonical_id).
    op.add_column("articles", sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.execute(
        "UPDATE articles AS a "
        "SET user_id = p.user_id "
        "FROM publications AS p "
        "WHERE a.publication_id = p.id AND a.user_id IS NULL"
    )
    op.alter_column("articles", "user_id", nullable=False)
    op.create_foreign_key(
        "fk_articles_user_id",
        "articles",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_articles_user_id", "articles", ["user_id"])
    op.execute("ALTER TABLE articles DROP CONSTRAINT IF EXISTS articles_canonical_id_key")
    op.create_unique_constraint(
        "uq_articles_user_canonical_id",
        "articles",
        ["user_id", "canonical_id"],
    )

    # 4. Add rolling summary columns to chat_sessions.
    op.add_column("chat_sessions", sa.Column("summary", sa.Text(), nullable=True))
    op.add_column(
        "chat_sessions",
        sa.Column("summarized_message_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )


def downgrade() -> None:
    op.drop_column("chat_sessions", "summarized_message_count")
    op.drop_column("chat_sessions", "summary")

    op.drop_constraint("uq_articles_user_canonical_id", "articles", type_="unique")
    op.create_unique_constraint("articles_canonical_id_key", "articles", ["canonical_id"])
    op.drop_index("ix_articles_user_id", table_name="articles")
    op.drop_constraint("fk_articles_user_id", "articles", type_="foreignkey")
    op.drop_column("articles", "user_id")

    op.drop_index("ix_publications_user_id", table_name="publications")
    op.drop_constraint("fk_publications_user_id", "publications", type_="foreignkey")
    op.drop_column("publications", "user_id")

    op.execute("DROP INDEX IF EXISTS ix_passages_embedding_hnsw")
    op.execute(
        "ALTER TABLE passages "
        "ALTER COLUMN embedding TYPE double precision[] "
        "USING embedding::real[]::double precision[]"
    )
