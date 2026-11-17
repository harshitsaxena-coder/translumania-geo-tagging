"""Alert generation (E11-7, E11-10): turn visit problems into alerts an administrator acts on.

Called inside the visit / registration transaction, so a visit and its alerts are saved
together. One *open* alert per console per type (``dedupe_key`` + a partial unique index):
a repeat adds an occurrence to it and raises its severity if needed, instead of a new alert.
New and escalated alerts queue email/SMS notifications (E11-11).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import get_logger
from app.core.rules import VerificationRules
from app.models import Alert, Asset, Hospital, User, Visit
from app.models.enums import (
    AlertSeverity,
    AlertStatus,
    AlertType,
    AssetStatus,
    VisitStatus,
    VisitType,
)
from app.modules.audit import service as audit
from app.modules.notifications.service import enqueue_for_alert
from app.modules.validation.rules import RuleResult

logger = get_logger("alerts")

OPEN_STATUSES = (AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED)
MAX_OCCURRENCES = 20  # details keep the latest ones

TITLES: dict[AlertType, str] = {
    AlertType.LOCATION_MISMATCH: "Location mismatch",
    AlertType.DATA_MISMATCH: "Details to confirm",
    AlertType.IMAGE_ISSUE: "Photo issue",
    AlertType.MULTIPLE_ANOMALIES: "Repeated problems",
    AlertType.OVERDUE_VISIT: "Overdue verification",
    AlertType.TAG_REPLACEMENT: "Tag needs attention",
    AlertType.CONDITION_REPORTED: "Condition reported",
}

_RULE_TYPES: dict[str, AlertType] = {
    "geo_fence": AlertType.LOCATION_MISMATCH,
    "gps_accuracy": AlertType.LOCATION_MISMATCH,
    "photo_reused": AlertType.IMAGE_ISSUE,
    "photo_quality": AlertType.IMAGE_ISSUE,
    "photo_freshness": AlertType.IMAGE_ISSUE,
    "location_change": AlertType.DATA_MISMATCH,
    "manual_entries": AlertType.MULTIPLE_ANOMALIES,
    "condition": AlertType.CONDITION_REPORTED,
}

# Registration review flags (E8) → alert type, with the administrator-facing text.
_FLAG_ALERTS: dict[str, tuple[AlertType, str]] = {
    "gps_weak": (AlertType.LOCATION_MISMATCH, "The location at registration was approximate."),
    "ref_not_allowed": (AlertType.DATA_MISMATCH, "The model number is not in the usual list."),
    "hospital_pending_review": (
        AlertType.DATA_MISMATCH,
        "The hospital was added in the field and needs approval.",
    ),
    "serial_barcode_ocr_mismatch": (
        AlertType.DATA_MISMATCH,
        "The barcode and the printed serial looked different.",
    ),
    "serial_corrected": (
        AlertType.DATA_MISMATCH,
        "The serial read from the label was changed by hand.",
    ),
    "label_photo_blurry": (AlertType.IMAGE_ISSUE, "The label photo was blurry."),
    "label_photo_exposure": (AlertType.IMAGE_ISSUE, "The label photo was too dark or too bright."),
    "label_photo_duplicate": (AlertType.IMAGE_ISSUE, "The label photo was uploaded before."),
    "photo_blurry": (AlertType.IMAGE_ISSUE, "The console photo was blurry."),
    "photo_exposure": (AlertType.IMAGE_ISSUE, "The console photo was too dark or too bright."),
    "photo_duplicate": (AlertType.IMAGE_ISSUE, "The console photo was uploaded before."),
    "tag_code_entry": (
        AlertType.TAG_REPLACEMENT,
        "The phone couldn't read the tag, so its printed code was typed. Check that the console "
        "photo shows this tag; the tag may need replacing.",
    ),
    "registered_without_tag": (
        AlertType.TAG_REPLACEMENT,
        "Registered without a working tag. Fit a tag to this console.",
    ),
}


def alert_type_for(result: RuleResult) -> AlertType | None:
    """Which alert a failing/warning rule raises (None for passes)."""
    if result.result == "pass":
        return None
    if result.rule == "entry_method":
        # Another console's label is a data problem; otherwise the tag simply wasn't usable.
        return AlertType.DATA_MISMATCH if result.result == "fail" else AlertType.TAG_REPLACEMENT
    return _RULE_TYPES.get(result.rule)


@dataclass(slots=True)
class _Raised:
    alert: Alert
    created: bool
    escalated: bool


async def _console(db: AsyncSession, asset: Asset) -> str:
    hospital = await db.get(Hospital, asset.hospital_id) if asset.hospital_id else None
    return (
        f"{asset.serial_number} at {hospital.name}, {hospital.city}"
        if hospital
        else (asset.serial_number)
    )


async def _open_alert(db: AsyncSession, key: str) -> Alert | None:
    return (
        await db.execute(
            select(Alert)
            .where(Alert.dedupe_key == key, Alert.status.in_(OPEN_STATUSES))
            .with_for_update()
        )
    ).scalar_one_or_none()


def _add_occurrence(alert: Alert, occurrence: dict[str, Any], message: str) -> bool:
    """Record a repeat on an open alert; returns True if it escalated to EXCEPTION."""
    details = dict(alert.details)
    occurrences = [*details.get("occurrences", []), occurrence][-MAX_OCCURRENCES:]
    details["occurrences"] = occurrences
    details["count"] = int(details.get("count", 1)) + 1
    alert.details = details
    alert.message = message[:500]
    if occurrence.get("visit_id"):
        alert.visit_id = uuid.UUID(occurrence["visit_id"])
    escalated = (
        occurrence.get("severity") == AlertSeverity.EXCEPTION.value
        and alert.severity == AlertSeverity.REVIEW
    )
    if escalated:
        alert.severity = AlertSeverity.EXCEPTION
    return escalated


async def _raise(
    db: AsyncSession,
    *,
    type_: AlertType,
    severity: AlertSeverity,
    key: str,
    message: str,
    now: datetime,
    asset_id: uuid.UUID | None = None,
    visit_id: uuid.UUID | None = None,
    subject_user_id: uuid.UUID | None = None,
    extra: dict[str, Any] | None = None,
) -> _Raised:
    occurrence = {"at": now.isoformat(), "severity": severity.value, "message": message,
                  "visit_id": str(visit_id) if visit_id else None, **(extra or {})}  # fmt: skip
    existing = await _open_alert(db, key)
    if existing is not None:
        return _Raised(existing, False, _add_occurrence(existing, occurrence, message))
    alert = Alert(
        id=uuid.uuid4(), type=type_, severity=severity, status=AlertStatus.OPEN,
        asset_id=asset_id, visit_id=visit_id, subject_user_id=subject_user_id,
        title=TITLES[type_], message=message[:500], dedupe_key=key,
        details={"count": 1, "occurrences": [occurrence]}, created_at=now, updated_at=now,
    )  # fmt: skip
    try:
        async with db.begin_nested():  # the unique index settles a race with another visit
            db.add(alert)
    except IntegrityError:  # pragma: no cover — concurrent visits on the same console
        existing = await _open_alert(db, key)
        if existing is None:
            raise
        return _Raised(existing, False, _add_occurrence(existing, occurrence, message))
    return _Raised(alert, True, False)


async def _after_raise(
    db: AsyncSession,
    settings: Settings,
    raised: _Raised,
    *,
    console: str,
    serial: str | None,
    actor_id: uuid.UUID | None,
    ip: str | None,
) -> None:
    alert = raised.alert
    if raised.created or raised.escalated:
        audit.record(
            db, action="alert.created" if raised.created else "alert.escalated",
            entity_type="alert", entity_id=alert.id, actor_id=actor_id, ip=ip,
            after={"type": alert.type.value, "severity": alert.severity.value,
                   "asset_id": str(alert.asset_id) if alert.asset_id else None},
        )  # fmt: skip
        queued = await enqueue_for_alert(db, settings, alert, console=console, serial=serial)
        logger.info(
            "alert raised",
            extra={"alert_id": str(alert.id), "type": alert.type.value,
                   "severity": alert.severity.value, "escalated": raised.escalated,
                   "notifications": queued},
        )  # fmt: skip


async def _exception_count(db: AsyncSession, since: datetime, **where: uuid.UUID) -> int:
    stmt = select(func.count()).where(
        Visit.type == VisitType.VERIFICATION,
        Visit.status == VisitStatus.EXCEPTION,
        Visit.created_at >= since,
    )
    for column, value in where.items():
        stmt = stmt.where(getattr(Visit, column) == value)
    return int(await db.scalar(stmt) or 0)


async def resolve_overdue(db: AsyncSession, asset: Asset, now: datetime, ip: str | None) -> None:
    """A visit closes the console's overdue alert automatically."""
    alert = await _open_alert(db, f"{AlertType.OVERDUE_VISIT.value}:{asset.id}")
    if alert is None:
        return
    alert.status = AlertStatus.RESOLVED
    alert.resolved_at = now
    alert.resolution_note = f"Visited on {now:%Y-%m-%d}."
    audit.record(
        db, action="alert.resolved", entity_type="alert", entity_id=alert.id, actor_id=None,
        ip=ip, after={"status": "RESOLVED", "auto": "visit"},
    )  # fmt: skip


async def raise_for_visit(
    db: AsyncSession,
    settings: Settings,
    *,
    visit: Visit,
    asset: Asset,
    results: list[RuleResult],
    user: User,
    rules: VerificationRules,
    now: datetime,
    ip: str | None,
) -> list[Alert]:
    """Alerts for a verification visit's warnings and failures, plus the repeated-problem rollup."""
    by_type: dict[AlertType, list[RuleResult]] = {}
    for result in results:
        type_ = alert_type_for(result)
        if type_ is not None:
            by_type.setdefault(type_, []).append(result)
    console = await _console(db, asset)
    raised: list[_Raised] = []
    for type_, problems in by_type.items():
        severity = (
            AlertSeverity.EXCEPTION
            if any(p.result == "fail" for p in problems)
            else AlertSeverity.REVIEW
        )
        raised.append(await _raise(
            db, type_=type_, severity=severity, key=f"{type_.value}:{asset.id}",
            message=" ".join(p.message for p in problems), now=now, asset_id=asset.id,
            visit_id=visit.id, extra={"rules": [p.rule for p in problems]},
        ))  # fmt: skip

    if visit.status == VisitStatus.EXCEPTION:
        since = now - timedelta(days=rules.manual_window_days)
        on_console = await _exception_count(db, since, asset_id=asset.id)
        if on_console >= rules.max_exceptions:
            raised.append(await _raise(
                db, type_=AlertType.MULTIPLE_ANOMALIES, severity=AlertSeverity.EXCEPTION,
                key=f"{AlertType.MULTIPLE_ANOMALIES.value}:{asset.id}", now=now,
                message=f"{on_console} exceptions on this console in the last "
                        f"{rules.manual_window_days} days.",
                asset_id=asset.id, visit_id=visit.id,
            ))  # fmt: skip
        by_user = await _exception_count(db, since, user_id=user.id)
        if by_user >= rules.max_exceptions:
            raised.append(await _raise(
                db, type_=AlertType.MULTIPLE_ANOMALIES, severity=AlertSeverity.EXCEPTION,
                key=f"{AlertType.MULTIPLE_ANOMALIES.value}:user:{user.id}", now=now,
                message=f"{by_user} exceptions in visits by {user.full_name} in the last "
                        f"{rules.manual_window_days} days.",
                visit_id=visit.id, subject_user_id=user.id,
            ))  # fmt: skip

    for item in raised:
        await _after_raise(db, settings, item, console=console, serial=asset.serial_number,
                           actor_id=user.id, ip=ip)  # fmt: skip
    await resolve_overdue(db, asset, now, ip)
    return [item.alert for item in raised]


async def raise_for_registration(
    db: AsyncSession,
    settings: Settings,
    *,
    visit: Visit,
    asset: Asset,
    flags: list[str],
    user: User,
    now: datetime,
    ip: str | None,
) -> list[Alert]:
    """Registration review notes become alerts so nothing flagged at registration is lost."""
    by_type: dict[AlertType, list[str]] = {}
    for flag in flags:
        if flag in _FLAG_ALERTS:
            type_, text = _FLAG_ALERTS[flag]
            by_type.setdefault(type_, []).append(text)
    console = await _console(db, asset)
    out = []
    for type_, texts in by_type.items():
        item = await _raise(
            db, type_=type_, severity=AlertSeverity.REVIEW, key=f"{type_.value}:{asset.id}",
            message="Registration: " + " ".join(texts), now=now, asset_id=asset.id,
            visit_id=visit.id, extra={"flags": [f for f in flags if _FLAG_ALERTS.get(f, (None,))[0] == type_]},
        )  # fmt: skip
        await _after_raise(db, settings, item, console=console, serial=asset.serial_number,
                           actor_id=user.id, ip=ip)  # fmt: skip
        out.append(item.alert)
    return out


async def flag_overdue(
    db: AsyncSession, settings: Settings, rules: VerificationRules, now: datetime | None = None
) -> int:
    """Daily job (E11-10): an alert for every console with no visit in ``overdue_after_days``."""
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=rules.overdue_after_days)
    last_seen = func.coalesce(Asset.last_visit_at, Asset.created_at)
    assets = (
        await db.execute(
            select(Asset).where(Asset.status != AssetStatus.RETIRED, last_seen < cutoff)
        )
    ).scalars().all()  # fmt: skip
    created = 0
    for asset in assets:
        key = f"{AlertType.OVERDUE_VISIT.value}:{asset.id}"
        if await _open_alert(db, key) is not None:
            continue  # already flagged; don't add a daily occurrence
        seen = asset.last_visit_at or asset.created_at
        item = await _raise(
            db, type_=AlertType.OVERDUE_VISIT, severity=AlertSeverity.REVIEW, key=key, now=now,
            message=f"No visit since {seen:%Y-%m-%d} (more than {rules.overdue_after_days} days).",
            asset_id=asset.id,
        )  # fmt: skip
        await _after_raise(db, settings, item, console=await _console(db, asset),
                           serial=asset.serial_number, actor_id=None, ip=None)  # fmt: skip
        created += 1
    await db.commit()
    logger.info("overdue check", extra={"checked": len(assets), "alerts_created": created})
    return created
