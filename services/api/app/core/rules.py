"""Business rules stored in ``app_settings`` (editable later from the admin Settings screen).

Defaults here apply when a key or field is missing, so new rules can ship before an admin sets
them, and a partially edited setting never breaks the API.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AppSetting


@dataclass(frozen=True, slots=True)
class ImageQualityRules:
    min_blur_score: float = 60.0
    duplicate_phash_distance: int = 6
    min_brightness: float = 40.0  # mean luminance 0-255: darker is "too dark"
    max_brightness: float = 235.0  # brighter is washed out / flash glare
    max_capture_age_s: int = 300


async def setting(db: AsyncSession, key: str) -> dict[str, Any]:
    value = (await db.execute(select(AppSetting.value).where(AppSetting.key == key))).scalar()
    return value if isinstance(value, dict) else {}


async def image_quality_rules(db: AsyncSession) -> ImageQualityRules:
    raw = await setting(db, "image_quality")
    defaults = ImageQualityRules()
    return ImageQualityRules(
        min_blur_score=float(raw.get("min_blur_score", defaults.min_blur_score)),
        duplicate_phash_distance=int(
            raw.get("duplicate_phash_distance", defaults.duplicate_phash_distance)
        ),
        min_brightness=float(raw.get("min_brightness", defaults.min_brightness)),
        max_brightness=float(raw.get("max_brightness", defaults.max_brightness)),
        max_capture_age_s=int(raw.get("max_capture_age_s", defaults.max_capture_age_s)),
    )


async def allowed_ref_numbers(db: AsyncSession) -> list[str]:
    """Model numbers (REF) the client operates, e.g. ["825D", "825Dx"]."""
    raw = (await setting(db, "asset_models")).get("allowed_ref_numbers", [])
    return [str(v) for v in raw] if isinstance(raw, list) else []


@dataclass(frozen=True, slots=True)
class VerificationRules:
    default_radius_m: float = 100.0  # geo-fence when the console has no radius of its own
    weak_accuracy_m: float = 50.0  # registrations/visits less accurate than this are flagged
    max_photo_age_min: float = 30.0  # photo must be taken during the visit
    # Consoles chosen from the nearby list (no tag, no label): this many in the window, by one
    # engineer or on one console, is an exception (setting "anomalies").
    manual_window_days: int = 7
    max_manual_entries: int = 2
    # This many EXCEPTION visits in the window, on one console or by one engineer, raises a
    # MULTIPLE_ANOMALIES alert (E11-7).
    max_exceptions: int = 3
    overdue_after_days: int = 60  # no visit for this long raises OVERDUE_VISIT (E11-10)


async def verification_rules(db: AsyncSession) -> VerificationRules:
    geofence = await setting(db, "geofence")
    location = await setting(db, "location")
    quality = await setting(db, "image_quality")
    anomalies = await setting(db, "anomalies")
    defaults = VerificationRules()
    return VerificationRules(
        manual_window_days=int(anomalies.get("window_days", defaults.manual_window_days)),
        max_manual_entries=int(anomalies.get("max_manual_entries", defaults.max_manual_entries)),
        max_exceptions=int(anomalies.get("max_exceptions", defaults.max_exceptions)),
        overdue_after_days=int(
            (await setting(db, "verification")).get(
                "overdue_after_days", defaults.overdue_after_days
            )
        ),
        default_radius_m=float(geofence.get("default_radius_m", defaults.default_radius_m)),
        weak_accuracy_m=float(location.get("weak_accuracy_m", defaults.weak_accuracy_m)),
        max_photo_age_min=float(quality.get("max_photo_age_min", defaults.max_photo_age_min)),
    )


@dataclass(frozen=True, slots=True)
class RetentionRules:
    """How long personal data that is no longer needed is kept (E14-6, DPDP Act)."""

    notifications_days: int = 90  # sent/failed alert emails and SMS (hold recipients' addresses)
    sessions_days: int = 30  # sign-in sessions, counted from when they expired


async def retention_rules(db: AsyncSession) -> RetentionRules:
    raw = await setting(db, "retention")
    defaults = RetentionRules()
    return RetentionRules(
        notifications_days=int(raw.get("notifications_days", defaults.notifications_days)),
        sessions_days=int(raw.get("sessions_days", defaults.sessions_days)),
    )
