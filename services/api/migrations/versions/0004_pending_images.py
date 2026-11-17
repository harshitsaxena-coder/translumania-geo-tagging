"""Images can exist before their visit: pending uploads (visit_id NULL), uploader, kind, brightness.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = sa.Enum(
    "VISIT_PHOTO", "LABEL_PHOTO", name="image_kind", native_enum=False, create_constraint=True,
    length=32,
)  # fmt: skip


def upgrade() -> None:
    op.add_column("visit_images", sa.Column("uploaded_by_id", sa.UUID(), nullable=True))
    op.add_column(
        "visit_images", sa.Column("kind", _KIND, server_default="VISIT_PHOTO", nullable=False)
    )
    op.add_column("visit_images", sa.Column("brightness", sa.Float(), nullable=True))
    op.alter_column("visit_images", "visit_id", existing_type=sa.UUID(), nullable=True)
    op.create_index("ix_visit_images_uploaded_by_id", "visit_images", ["uploaded_by_id"])
    op.create_foreign_key(
        op.f("fk_visit_images_uploaded_by_id_users"),
        "visit_images",
        "users",
        ["uploaded_by_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.execute("DELETE FROM visit_images WHERE visit_id IS NULL")  # pending uploads can't survive
    op.drop_constraint(
        op.f("fk_visit_images_uploaded_by_id_users"), "visit_images", type_="foreignkey"
    )
    op.drop_index("ix_visit_images_uploaded_by_id", table_name="visit_images")
    op.alter_column("visit_images", "visit_id", existing_type=sa.UUID(), nullable=False)
    op.drop_column("visit_images", "brightness")
    op.drop_column("visit_images", "kind")
    op.drop_column("visit_images", "uploaded_by_id")
