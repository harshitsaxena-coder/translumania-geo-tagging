"""Reading and changing the business rules (E12-11).

Values shown are the ones in force (stored value, else the built-in default), read through the
same loaders the rules use, so the screen can never disagree with the system. A change applies
to the next upload / visit / registration (rules are read per request; no restart). Each changed
section is audited (old and new values of the changed fields) in the same transaction.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import extra_fields
from app.core.logging import get_logger
from app.core.rules import (
    allowed_ref_numbers,
    image_quality_rules,
    retention_rules,
    verification_rules,
)
from app.models import AppSetting, User
from app.modules.alerts.schemas import UserRef
from app.modules.audit import service as audit
from app.modules.notifications.service import notification_rules
from app.modules.settings.schemas import (
    Anomalies,
    ConsoleModels,
    ExtraField,
    ExtraFields,
    Geofence,
    Location,
    Notifications,
    Photos,
    Retention,
    SectionChange,
    SettingsOut,
    SettingsUpdate,
    Verification,
)

logger = get_logger("settings")

# Screen section → app_settings key.
KEYS = {
    "geofence": "geofence",
    "location": "location",
    "photos": "image_quality",
    "anomalies": "anomalies",
    "verification": "verification",
    "console_models": "asset_models",
    "notifications": "notifications",
    "retention": "retention",
    "extra_fields": "extra_fields",
}


async def read(db: AsyncSession) -> SettingsOut:
    rules = await verification_rules(db)
    quality = await image_quality_rules(db)
    notify = await notification_rules(db)
    keep = await retention_rules(db)
    rows = (await db.execute(select(AppSetting).where(AppSetting.key.in_(KEYS.values())))).scalars()
    by_key = {r.key: r for r in rows}
    editors = {r.updated_by_id for r in by_key.values() if r.updated_by_id}
    names = (
        {u.id: UserRef.model_validate(u) for u in
         (await db.execute(select(User).where(User.id.in_(editors)))).scalars()}
        if editors else {}
    )  # fmt: skip
    changes = [
        SectionChange(
            section=section,
            updated_at=row.updated_at,
            updated_by=names.get(row.updated_by_id) if row.updated_by_id else None,
        )
        for section, key in KEYS.items()
        if (row := by_key.get(key)) is not None and row.updated_by_id is not None
    ]
    return SettingsOut(
        geofence=Geofence(default_radius_m=round(rules.default_radius_m)),
        location=Location(weak_accuracy_m=rules.weak_accuracy_m),
        photos=Photos(
            min_blur_score=quality.min_blur_score,
            min_brightness=quality.min_brightness,
            max_brightness=quality.max_brightness,
            max_photo_age_min=rules.max_photo_age_min,
        ),
        anomalies=Anomalies(
            window_days=rules.manual_window_days,
            max_manual_entries=rules.max_manual_entries,
            max_exceptions=rules.max_exceptions,
        ),
        verification=Verification(overdue_after_days=rules.overdue_after_days),
        console_models=ConsoleModels(allowed_ref_numbers=await allowed_ref_numbers(db)),
        notifications=Notifications(
            email_enabled=notify.email_enabled,
            sms_enabled=notify.sms_enabled,
            email_min_severity=notify.email_min_severity,
            sms_min_severity=notify.sms_min_severity,
        ),
        retention=Retention(
            notifications_days=keep.notifications_days, sessions_days=keep.sessions_days
        ),
        extra_fields=ExtraFields(
            fields=[ExtraField.model_validate(f) for f in await extra_fields.definitions(db)]
        ),
        changes=changes,
    )


async def _apply(
    db: AsyncSession,
    section: str,
    values: BaseModel,
    in_force: BaseModel,
    admin: User,
    ip: str | None,
) -> bool:
    key = KEYS[section]
    row = (
        await db.execute(select(AppSetting).where(AppSetting.key == key).with_for_update())
    ).scalar_one_or_none()
    if row is None:
        row = AppSetting(key=key, value={})
        db.add(row)
    new: dict[str, Any] = values.model_dump(mode="json")
    # Compare with the values in force (defaults included), so the audit shows real changes.
    before, after = audit.diff(in_force.model_dump(mode="json"), new)
    if not after:
        return False
    row.value = {**row.value, **new}  # keeps fields the screen doesn't show
    row.updated_by_id = admin.id
    audit.record(
        db, action="settings.updated", entity_type="setting", entity_id=key, actor_id=admin.id,
        ip=ip, before=before, after=after,
    )  # fmt: skip
    return True


async def update(
    db: AsyncSession, body: SettingsUpdate, admin: User, ip: str | None
) -> SettingsOut:
    current = await read(db)
    changed = [
        section
        for section in KEYS
        if (values := getattr(body, section)) is not None
        and await _apply(db, section, values, getattr(current, section), admin, ip)
    ]
    await db.commit()
    logger.info("settings updated", extra={"sections": changed, "user_id": str(admin.id)})
    return await read(db)
