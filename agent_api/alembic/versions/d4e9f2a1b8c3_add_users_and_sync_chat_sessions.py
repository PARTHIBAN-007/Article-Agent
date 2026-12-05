"""add users and sync chat sessions

Revision ID: d4e9f2a1b8c3
Revises: c3f8a1b2d5e7
Create Date: 2026-12-05
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d4e9f2a1b8c3"
down_revision: Union[str, Sequence[str], None] = "c3f8a1b2d5e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create users table, clear legacy browser-user sessions, and link chat_sessions.user_id to users.id."""
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # Clear legacy unauthenticated browser-user sessions before enforcing UUID FK.
    op.execute("DELETE FROM chat_messages")
    op.execute("DELETE FROM chat_sessions")

    op.add_column(
        "chat_sessions",
        sa.Column("title", sa.String(length=255), nullable=False, server_default="New chat"),
    )
    op.alter_column(
        "chat_sessions",
        "user_id",
        existing_type=sa.String(length=255),
        type_=postgresql.UUID(as_uuid=True),
        postgresql_using="user_id::uuid",
        existing_nullable=False,
    )
    op.create_foreign_key(
        "fk_chat_sessions_user_id_users",
        "chat_sessions",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_chat_sessions_user_id", "chat_sessions", ["user_id"], unique=False)
    op.create_index(
        "ix_chat_sessions_user_id_updated_at",
        "chat_sessions",
        ["user_id", "updated_at"],
        unique=False,
    )

    op.add_column("chat_messages", sa.Column("trace_id", sa.String(length=64), nullable=True))


def downgrade() -> None:
    """Revert user auth tables and restore chat_sessions.user_id as string."""
    op.drop_column("chat_messages", "trace_id")
    op.drop_index("ix_chat_sessions_user_id_updated_at", table_name="chat_sessions")
    op.drop_index("ix_chat_sessions_user_id", table_name="chat_sessions")
    op.drop_constraint("fk_chat_sessions_user_id_users", "chat_sessions", type_="foreignkey")
    op.alter_column(
        "chat_sessions",
        "user_id",
        existing_type=postgresql.UUID(as_uuid=True),
        type_=sa.String(length=255),
        postgresql_using="user_id::text",
        existing_nullable=False,
    )
    op.drop_column("chat_sessions", "title")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
