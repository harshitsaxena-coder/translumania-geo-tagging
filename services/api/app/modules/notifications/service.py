"""Alert notifications (E11-11): who is told, what the message says, and reliable delivery.

When an alert is raised (or escalates from REVIEW to EXCEPTION) one notification per channel per
active administrator is written to the ``notifications`` outbox *in the same transaction*. The
dispatcher (a background task in the API, or the ``send-notifications`` command) sends due rows
with ``FOR UPDATE SKIP LOCKED`` so several API replicas never send the same message twice, and
retries failures with back-off. Which severities go to which channel is configurable in
``app_settings`` (key ``notifications``). Logs carry ids and counts only, never recipients.
"""

from __future__ import annotations

import asyncio
import re
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.logging import get_logger
from app.core.rules import setting
from app.models import Alert, Notification, User
from app.models.enums import AlertSeverity, NotificationChannel, NotificationStatus, Role
from app.modules.notifications.channels import (
    DeliveryError,
    email_configured,
    send_email,
    send_sms,
    sms_configured,
)

logger = get_logger("notifications")

E164 = re.compile(r"^\+[1-9]\d{7,14}$")
BACKOFF_S = (60, 300, 1800, 7200)  # then FAILED
MAX_ATTEMPTS = len(BACKOFF_S) + 1
_RANK = {AlertSeverity.REVIEW: 1, AlertSeverity.EXCEPTION: 2}
_WORD = {AlertSeverity.REVIEW: "Needs review", AlertSeverity.EXCEPTION: "Exception"}


@dataclass(frozen=True, slots=True)
class NotificationRules:
    email_enabled: bool = True
    sms_enabled: bool = True
    email_min_severity: AlertSeverity = AlertSeverity.REVIEW
    sms_min_severity: AlertSeverity = AlertSeverity.EXCEPTION


async def notification_rules(db: AsyncSession) -> NotificationRules:
    raw = await setting(db, "notifications")
    defaults = NotificationRules()

    def severity(key: str, default: AlertSeverity) -> AlertSeverity:
        value = raw.get(key, default.value)
        return AlertSeverity(value) if value in AlertSeverity.__members__ else default

    return NotificationRules(
        email_enabled=bool(raw.get("email_enabled", defaults.email_enabled)),
        sms_enabled=bool(raw.get("sms_enabled", defaults.sms_enabled)),
        email_min_severity=severity("email_min_severity", defaults.email_min_severity),
        sms_min_severity=severity("sms_min_severity", defaults.sms_min_severity),
    )


def phone_e164(mobile: str | None) -> str | None:
    if not mobile:
        return None
    number = re.sub(r"[\s()-]", "", mobile)
    return number if E164.match(number) else None


def email_text(settings: Settings, alert: Alert, console: str) -> tuple[str, str]:
    word = _WORD[alert.severity]
    subject = f"[Geo Tagging] {word}: {alert.title} · {console}"[:200]
    body = (
        f"{word}: {alert.title}\n\n"
        f"{alert.message}\n\n"
        f"Console: {console}\n"
        f"Raised: {alert.created_at:%Y-%m-%d %H:%M} UTC\n\n"
        f"Open the alert: {settings.admin_base_url}/alerts?alert={alert.id}\n\n"
        "You receive this because you are a Geo Tagging administrator.\n"
    )
    return subject, body


def sms_text(alert: Alert, serial: str | None) -> str:
    console = f", console {serial}" if serial else ""
    return (
        f"Geo Tagging {_WORD[alert.severity]}: {alert.title}{console}. Details in the dashboard."[
            :160
        ]
    )


async def enqueue_for_alert(
    db: AsyncSession, settings: Settings, alert: Alert, *, console: str, serial: str | None
) -> int:
    """Queue email/SMS for a new or escalated alert (same transaction). Returns rows queued."""
    rules = await notification_rules(db)
    rank = _RANK[alert.severity]
    want_email = (
        email_configured(settings)
        and rules.email_enabled
        and rank >= _RANK[rules.email_min_severity]
    )
    want_sms = (
        sms_configured(settings) and rules.sms_enabled and rank >= _RANK[rules.sms_min_severity]
    )
    if not (want_email or want_sms):
        return 0
    admins = (
        await db.execute(select(User).where(User.role == Role.ADMIN, User.is_active.is_(True)))
    ).scalars()
    subject, body = email_text(settings, alert, console)
    text = sms_text(alert, serial)
    queued = 0
    for admin in admins:
        if want_email and admin.email:
            db.add(Notification(alert_id=alert.id, channel=NotificationChannel.EMAIL,
                                recipient=admin.email, subject=subject, body=body))  # fmt: skip
            queued += 1
        number = phone_e164(admin.mobile)
        if want_sms and number:
            db.add(Notification(alert_id=alert.id, channel=NotificationChannel.SMS,
                                recipient=number, subject=subject, body=text))  # fmt: skip
            queued += 1
    return queued


async def dispatch_due(
    db: AsyncSession,
    settings: Settings,
    *,
    now: datetime | None = None,
    limit: int = 20,
    sms_transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, int]:
    """Send due notifications once. Safe to run on several replicas at the same time."""
    now = now or datetime.now(UTC)
    rows = (
        await db.execute(
            select(Notification)
            .where(Notification.status == NotificationStatus.PENDING,
                   Notification.next_attempt_at <= now)
            .order_by(Notification.next_attempt_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    ).scalars().all()  # fmt: skip
    counts = {"sent": 0, "retry": 0, "failed": 0}
    for row in rows:
        row.attempts += 1
        try:
            if row.channel == NotificationChannel.EMAIL:
                if not email_configured(settings):
                    raise DeliveryError("email is not configured")
                await send_email(settings, row.recipient, row.subject, row.body)
            else:
                if not sms_configured(settings):
                    raise DeliveryError("SMS is not configured")
                await send_sms(settings, row.recipient, row.body, transport=sms_transport)
        except DeliveryError as exc:
            row.last_error = str(exc)[:300]
            if row.attempts >= MAX_ATTEMPTS:
                row.status = NotificationStatus.FAILED
                counts["failed"] += 1
            else:
                row.next_attempt_at = now + timedelta(seconds=BACKOFF_S[row.attempts - 1])
                counts["retry"] += 1
            continue
        row.status = NotificationStatus.SENT
        row.sent_at = now
        row.last_error = None
        counts["sent"] += 1
    await db.commit()
    if rows:
        logger.info("notifications dispatched", extra=counts)
    return counts


async def run_dispatcher(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    stop: asyncio.Event,
) -> None:
    """Background loop in the API process (interval ``GEO_NOTIFY_INTERVAL_SECONDS``)."""
    interval = settings.notify_interval_seconds
    while not stop.is_set():
        try:
            async with sessionmaker() as db:
                await dispatch_due(db, settings)
        except Exception:  # keep the loop alive; the error is logged
            logger.exception("notification dispatch failed")
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=interval)
