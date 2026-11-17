"""Validation engine for visits (tasks E11-1, E11-3, E11-5, E11-6).

Each rule looks at one aspect of a visit and returns ``pass``, ``warn`` (needs review) or
``fail`` (exception) with a plain-language message for the engineer and structured details for
the dashboard. Rules are pure functions of a ``VisitContext``, so every boundary is unit-tested;
thresholds come from ``app_settings`` (``VerificationRules``).

Identification (E10-3): NFC passes; a label scan confirmed by the server still needs review (the
tag needs fixing); a label showing another serial is an exception; a console chosen from the nearby
list needs review, and repeated nearby picks are an exception.

Outcome (E11-6): any ``fail`` → EXCEPTION; else any ``warn`` → NEEDS_REVIEW; else VERIFIED.
Rules that need data a visit doesn't have (e.g. no baseline) warn rather than pass, so missing
evidence is never silently accepted.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from app.core.rules import VerificationRules
from app.models.enums import Condition, EntryMethod, VisitStatus

Result = Literal["pass", "warn", "fail"]
EARTH_RADIUS_M = 6_371_000.0


@dataclass(frozen=True, slots=True)
class RuleResult:
    rule: str
    result: Result
    message: str  # shown to the engineer (empty for passes)
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class VisitContext:
    # Console master data
    baseline_lat: float | None
    baseline_lng: float | None
    geofence_radius_m: float | None
    floor: str | None
    room: str | None
    # What the engineer reported
    lat: float
    lng: float
    accuracy_m: float
    new_floor: str | None
    new_room: str | None
    condition: Condition
    # The visit photo (checks from the upload pipeline)
    photo_checks: dict[str, Any]
    photo_uploaded_at: datetime
    now: datetime
    rules: VerificationRules
    # How the console was identified (E10): the tag, its label (serial read by the server from
    # the label photo) or chosen from the nearby list with a reason.
    entry_method: EntryMethod = EntryMethod.NFC
    manual_reason: str | None = None
    label_serial: str | None = None
    serial_match: bool | None = None
    # Earlier nearby-list picks in the anomaly window (this visit not included).
    manual_by_user: int = 0
    manual_on_console: int = 0


def distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle (haversine) distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def human_distance(metres: float) -> str:
    return f"{metres / 1000:.1f} km" if metres >= 1000 else f"{round(metres)} m"


def _norm_serial(value: str) -> str:
    return re.sub(r"[\s-]", "", value).upper()


def serial_matches(read: str | None, serial: str) -> bool | None:
    """Server-read label serial vs the console's: None when nothing could be read."""
    if not read:
        return None
    return _norm_serial(read) == _norm_serial(serial)


def _same(a: str | None, b: str | None) -> bool:
    return " ".join((a or "").split()).casefold() == " ".join((b or "").split()).casefold()


# ---------------------------------------------------------------- location (E11-3)


def geo_fence(ctx: VisitContext) -> RuleResult:
    if ctx.baseline_lat is None or ctx.baseline_lng is None:
        return RuleResult("geo_fence", "warn", "This console has no recorded position yet.")
    radius = ctx.geofence_radius_m or ctx.rules.default_radius_m
    distance = distance_m(ctx.baseline_lat, ctx.baseline_lng, ctx.lat, ctx.lng)
    details = {"distance_m": round(distance, 1), "radius_m": radius, "accuracy_m": ctx.accuracy_m}
    if distance + ctx.accuracy_m <= radius:
        return RuleResult("geo_fence", "pass", "", details)
    if distance - ctx.accuracy_m > radius:
        return RuleResult(
            "geo_fence",
            "fail",
            f"You are {human_distance(distance)} from where this console was registered "
            f"(allowed {human_distance(radius)}).",
            details,
        )
    return RuleResult(
        "geo_fence",
        "warn",
        f"Your location is uncertain: about {human_distance(distance)} from the console's "
        f"recorded position, ± {human_distance(ctx.accuracy_m)}.",
        details,
    )


def gps_accuracy(ctx: VisitContext) -> RuleResult:
    details = {"accuracy_m": ctx.accuracy_m, "limit_m": ctx.rules.weak_accuracy_m}
    if ctx.accuracy_m <= ctx.rules.weak_accuracy_m:
        return RuleResult("gps_accuracy", "pass", "", details)
    return RuleResult(
        "gps_accuracy",
        "warn",
        f"The location was only accurate to {human_distance(ctx.accuracy_m)}.",
        details,
    )


def location_change(ctx: VisitContext) -> RuleResult:
    changes = {}
    if not _same(ctx.floor, ctx.new_floor):
        changes["floor"] = {"from": ctx.floor, "to": ctx.new_floor}
    if not _same(ctx.room, ctx.new_room):
        changes["room"] = {"from": ctx.room, "to": ctx.new_room}
    if not changes:
        return RuleResult("location_change", "pass", "")
    parts = [
        f"{name.title()} changed from {c['from'] or '—'} to {c['to'] or '—'}"
        for name, c in changes.items()
    ]
    return RuleResult(
        "location_change",
        "warn",
        "; ".join(parts) + ". An administrator will confirm the change.",
        {"changes": changes},
    )


# ---------------------------------------------------------------- photo (E11-5)


def photo_quality(ctx: VisitContext) -> RuleResult:
    result = ctx.photo_checks.get("result", {})
    problems = []
    if result.get("blur_ok") is False:
        problems.append("blurry")
    if result.get("brightness_ok") is False:
        problems.append("too dark or too bright")
    if not problems:
        return RuleResult("photo_quality", "pass", "")
    return RuleResult(
        "photo_quality", "warn", f"The photo is {' and '.join(problems)}.", {"problems": problems}
    )


def photo_reused(ctx: VisitContext) -> RuleResult:
    duplicate = ctx.photo_checks.get("result", {}).get("duplicate")
    if not duplicate:
        return RuleResult("photo_reused", "pass", "")
    return RuleResult(
        "photo_reused",
        "fail",
        "This photo was uploaded before. Each visit needs a new photo taken on site.",
        {"duplicate": duplicate},
    )


def photo_freshness(ctx: VisitContext) -> RuleResult:
    age_min = (ctx.now - ctx.photo_uploaded_at).total_seconds() / 60
    details = {"age_min": round(age_min, 1), "limit_min": ctx.rules.max_photo_age_min}
    if age_min <= ctx.rules.max_photo_age_min:
        return RuleResult("photo_freshness", "pass", "", details)
    return RuleResult(
        "photo_freshness",
        "warn",
        f"The photo was taken {round(age_min)} minutes before the visit was submitted.",
        details,
    )


# ---------------------------------------------------------------- condition


def condition(ctx: VisitContext) -> RuleResult:
    if ctx.condition == Condition.GOOD:
        return RuleResult("condition", "pass", "")
    text = "needs service" if ctx.condition == Condition.NEEDS_SERVICE else "is damaged"
    return RuleResult(
        "condition",
        "warn",
        f"You reported that the console {text}.",
        {"condition": ctx.condition.value},
    )


# ---------------------------------------------------------------- identification (E10-3)


def entry_method(ctx: VisitContext) -> RuleResult:
    details: dict[str, Any] = {"entry_method": ctx.entry_method.value}
    if ctx.entry_method == EntryMethod.NFC:
        return RuleResult("entry_method", "pass", "", details)
    if ctx.entry_method == EntryMethod.TAG_CODE:
        return RuleResult(
            "entry_method",
            "warn",
            "The tag's code was typed because the phone couldn't read the tag. An administrator "
            "will check the photo; the tag may need replacing.",
            details,
        )
    if ctx.entry_method == EntryMethod.LABEL_SCAN:
        details |= {"label_serial": ctx.label_serial, "serial_match": ctx.serial_match}
        if ctx.serial_match is False:
            return RuleResult(
                "entry_method",
                "fail",
                f"The label photo shows serial {ctx.label_serial}, which is not this console.",
                details,
            )
        if ctx.serial_match is None:
            return RuleResult(
                "entry_method",
                "warn",
                "The serial on the label photo couldn't be confirmed. An administrator will check "
                "the photo.",
                details,
            )
        return RuleResult(
            "entry_method",
            "warn",
            "The console was identified from its label because the NFC tag wasn't used. The tag "
            "may need replacing.",
            details,
        )
    details["manual_reason"] = ctx.manual_reason
    return RuleResult(
        "entry_method",
        "warn",
        f"The console was chosen from the nearby list ({ctx.manual_reason}). An administrator "
        "will confirm it.",
        details,
    )


def manual_entries(ctx: VisitContext) -> RuleResult:
    if ctx.entry_method != EntryMethod.MANUAL:
        return RuleResult("manual_entries", "pass", "")
    by_user, on_console = ctx.manual_by_user + 1, ctx.manual_on_console + 1
    limit, days = ctx.rules.max_manual_entries, ctx.rules.manual_window_days
    details = {"by_user": by_user, "on_console": on_console, "limit": limit, "window_days": days}
    if by_user >= limit:
        message = (
            f"You have chosen {by_user} consoles from the nearby list in the last {days} days."
        )
    elif on_console >= limit:
        message = (
            f"This console has been chosen from the nearby list {on_console} times in the last "
            f"{days} days."
        )
    else:
        return RuleResult("manual_entries", "pass", "", details)
    return RuleResult("manual_entries", "fail", message, details)


RULES: tuple[Callable[[VisitContext], RuleResult], ...] = (
    entry_method,
    manual_entries,
    geo_fence,
    gps_accuracy,
    photo_reused,
    photo_quality,
    photo_freshness,
    location_change,
    condition,
)


def evaluate(ctx: VisitContext) -> list[RuleResult]:
    return [rule(ctx) for rule in RULES]


def outcome(results: list[RuleResult]) -> VisitStatus:
    """Status machine (E11-6): the worst result decides."""
    if any(r.result == "fail" for r in results):
        return VisitStatus.EXCEPTION
    if any(r.result == "warn" for r in results):
        return VisitStatus.NEEDS_REVIEW
    return VisitStatus.VERIFIED
