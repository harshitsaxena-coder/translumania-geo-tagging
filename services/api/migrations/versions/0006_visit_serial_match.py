"""Fallback identification (E10): whether a label scan's serial matched the console.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # NULL: not a label scan, or the server couldn't read the label's serial.
    op.add_column("visits", sa.Column("serial_match", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("visits", "serial_match")
