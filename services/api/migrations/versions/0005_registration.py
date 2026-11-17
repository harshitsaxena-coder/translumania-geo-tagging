"""Registration (E8): hospital status + creator, idempotent visit submissions.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = sa.Enum(
    "ACTIVE", "PENDING_REVIEW", name="hospital_status", native_enum=False, create_constraint=True,
    length=32,
)  # fmt: skip


def upgrade() -> None:
    op.add_column(
        "hospitals", sa.Column("status", _STATUS, server_default="ACTIVE", nullable=False)
    )
    op.add_column("hospitals", sa.Column("created_by_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_hospitals_created_by_id_users"),
        "hospitals",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column("visits", sa.Column("client_submission_id", sa.UUID(), nullable=True))
    op.create_unique_constraint(
        op.f("uq_visits_client_submission_id"), "visits", ["client_submission_id"]
    )


def downgrade() -> None:
    op.drop_constraint(op.f("uq_visits_client_submission_id"), "visits", type_="unique")
    op.drop_column("visits", "client_submission_id")
    op.drop_constraint(op.f("fk_hospitals_created_by_id_users"), "hospitals", type_="foreignkey")
    op.drop_column("hospitals", "created_by_id")
    op.drop_column("hospitals", "status")
