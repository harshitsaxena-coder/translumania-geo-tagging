"""NFC tags: code sequence (TG-0001, ...), revoke reason and replacement link.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Sequence (not max()+1) so concurrent batches never produce the same code. Gaps after a
    # rolled-back batch are harmless: codes are labels, not counts.
    op.execute("CREATE SEQUENCE nfc_tag_code_seq START 1 MINVALUE 1")
    op.add_column("nfc_tags", sa.Column("revoke_reason", sa.String(length=300), nullable=True))
    op.add_column("nfc_tags", sa.Column("replaced_by_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_nfc_tags_replaced_by_id_nfc_tags"),
        "nfc_tags",
        "nfc_tags",
        ["replaced_by_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_nfc_tags_replaced_by_id_nfc_tags"), "nfc_tags", type_="foreignkey")
    op.drop_column("nfc_tags", "replaced_by_id")
    op.drop_column("nfc_tags", "revoke_reason")
    op.execute("DROP SEQUENCE IF EXISTS nfc_tag_code_seq")
