"""Retention clean-up (E14-6, India's DPDP Act: keep personal data only as long as needed).

Deleted, after the periods in the admin setting "retention":

- sent and failed alert emails/SMS (the outbox holds recipients' email addresses and phone
  numbers; pending ones are never deleted);
- sign-in sessions (refresh tokens, with IP and browser) that expired that long ago. Expired
  tokens can't be used anyway; keeping them a while longer preserves theft detection history.

Kept on purpose: visits, photos and consoles (the client's records; their retention is a client
decision), and the audit trail (append-only by design). Runs from ``python -m app.cli
purge-expired`` (daily). Each run is audited and logged with counts only.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.rules import retention_rules
from app.models import Notification, RefreshToken
from app.models.enums import NotificationStatus
from app.modules.audit import service as audit

logger = get_logger("retention")


async def purge_expired(db: AsyncSession, now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(UTC)
    rules = await retention_rules(db)
    notifications = await db.execute(
        delete(Notification).where(
            Notification.status.in_([NotificationStatus.SENT, NotificationStatus.FAILED]),
            Notification.created_at < now - timedelta(days=rules.notifications_days),
        )
    )
    sessions = await db.execute(
        delete(RefreshToken).where(
            RefreshToken.expires_at < now - timedelta(days=rules.sessions_days)
        )
    )
    counts = {
        "notifications": int(notifications.rowcount or 0),  # type: ignore[attr-defined]
        "sessions": int(sessions.rowcount or 0),  # type: ignore[attr-defined]
    }
    audit.record(
        db, action="retention.purged", entity_type="retention", entity_id=None, actor_id=None,
        after={**counts, "notifications_days": rules.notifications_days,
               "sessions_days": rules.sessions_days},
    )  # fmt: skip
    await db.commit()
    logger.info("retention purge", extra={"deleted": counts})
    return counts
