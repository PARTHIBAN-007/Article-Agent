"""add passage validity and full-text search columns

Revision ID: c3f8a1b2d5e7
Revises: c3d8e1f5a7b2
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c3f8a1b2d5e7"
down_revision: Union[str, Sequence[str], None] = "c3d8e1f5a7b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
