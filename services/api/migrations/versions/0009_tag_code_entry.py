"""Tag-less fallbacks (E10-5): visits can identify the tag by typing its printed TG code.

Registering without a working tag (E10-6) reuses entry_method MANUAL with its required reason.

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-17
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_METHODS = ("NFC", "LABEL_SCAN", "MANUAL")
_NEW_METHODS = (*_OLD_METHODS, "TAG_CODE")


def _method_check(values: tuple[str, ...]) -> str:
    return "entry_method IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_visits_entry_method"), "visits", type_="check")
    op.create_check_constraint("entry_method", "visits", _method_check(_NEW_METHODS))


def downgrade() -> None:
    # Typed-code visits become manual entries, with a reason so the manual_reason check holds.
    op.execute(
        "UPDATE visits SET entry_method = 'MANUAL', "
        "manual_reason = COALESCE(manual_reason, 'Tag code typed') WHERE entry_method = 'TAG_CODE'"
    )
    op.drop_constraint(op.f("ck_visits_entry_method"), "visits", type_="check")
    op.create_check_constraint("entry_method", "visits", _method_check(_OLD_METHODS))
