"""CSV exports of consoles, visits and alerts with the same filters and order as the lists (E12-4).

The rows are counted first (refusing very large exports with a clear error), then streamed in
batches from a session of the export's own, so a 50,000-row file never sits in memory and the
request's session can commit the audit entry before the download starts. Times are written in
India time (IST). No phone numbers or email addresses are exported.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, cast

from sqlalchemy import Select, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core import db as database
from app.core import extra_fields
from app.core.errors import AppError
from app.core.rules import verification_rules
from app.core.sorting import apply_sort
from app.models import Alert, Asset, Hospital, User, Visit
from app.models.enums import AlertSeverity, AssetStatus
from app.modules.alerts import service as alerts
from app.modules.assets import service as assets
from app.modules.exports.csvfile import BOM, Cell, encode
from app.modules.visits import queries as visits

EXPORT_LIMIT = 100_000
BATCH = 1_000


class ExportTooLargeError(AppError):
    status_code = 422
    code = "export_too_large"


@dataclass(frozen=True, slots=True)
class Export:
    name: str  # "consoles", "visits", "alerts": also the file name prefix
    rows: int
    stream: AsyncIterator[str]

    @property
    def filename(self) -> str:
        return f"{self.name}-{datetime.now(UTC).date().isoformat()}.csv"


def label(value: StrEnum | None) -> str | None:
    """NEEDS_REVIEW → "Needs review" (what the dashboard shows)."""
    return value.value.replace("_", " ").capitalize() if value is not None else None


async def _rows_or_refuse(db: AsyncSession, count: Select[Any]) -> int:
    rows = int(await db.scalar(count) or 0)
    if rows > EXPORT_LIMIT:
        raise ExportTooLargeError(
            f"{rows:,} rows match; exports are limited to {EXPORT_LIMIT:,}. Narrow the filters.",
            details={"rows": rows, "limit": EXPORT_LIMIT},
        )
    return rows


async def _stream(
    header: Sequence[str], stmt: Select[Any], to_row: Callable[[Sequence[Any]], Sequence[Cell]]
) -> AsyncIterator[str]:
    yield BOM + encode([header])
    async with database.get_sessionmaker()() as session:
        result = await session.stream(stmt.limit(EXPORT_LIMIT).execution_options(yield_per=BATCH))
        async for part in result.partitions():
            yield encode(to_row(r) for r in part)


# ---------------------------------------------------------------- extra questions (E12-15)


def _questions(defs: list[dict[str, Any]], form: str | None) -> list[tuple[str, str]]:
    """(key, column title) for every question asked on this form (all forms when None)."""
    return [
        (str(f["key"]), str(f.get("label") or f["key"]))
        for f in defs
        if form is None or f.get("where") in (form, "both")
    ]


def _answer(extra: dict[str, Any] | None, key: str) -> Cell:
    value = (extra or {}).get(key)
    return value if isinstance(value, str | int | float | bool) else None


# ---------------------------------------------------------------- consoles

CONSOLE_HEADER = (
    "Serial", "REF", "Model", "Status", "Hospital", "City", "Region", "Floor", "Room",
    "Exact location", "Latitude", "Longitude", "Allowed distance (m)", "Tag", "Open alerts",
    "Overdue", "Last visit (IST)", "Last verified (IST)", "Registered (IST)",
)  # fmt: skip


async def consoles(db: AsyncSession, filters: assets.AssetFilters, sort: str | None) -> Export:
    now = datetime.now(UTC)
    cutoff = assets._cutoff(await verification_rules(db), now)
    rows = await _rows_or_refuse(
        db, assets._filtered(select(func.count(Asset.id)), filters, cutoff)
    )
    stmt = apply_sort(
        assets._filtered(
            select(Asset, assets._open_alerts, assets._active_tag, Hospital.name, Hospital.city,
                   Hospital.region),
            filters, cutoff,
        ),
        sort, assets._SORT, "serial", Asset.id,
    )  # fmt: skip

    asked = _questions(await extra_fields.definitions(db), "registration")

    def to_row(r: Sequence[Any]) -> Sequence[Cell]:
        a: Asset = r[0]
        seen = a.last_visit_at or a.created_at
        return (
            a.serial_number, a.ref_number, a.model, label(a.status), r[3], r[4], r[5], a.floor,
            a.room, a.exact_location, a.baseline_lat, a.baseline_lng, a.geofence_radius_m, r[2],
            int(r[1] or 0), a.status != AssetStatus.RETIRED and seen < cutoff, a.last_visit_at,
            a.last_verified_at, a.registered_at or a.created_at,
            *(_answer(a.extra, key) for key, _ in asked),
        )  # fmt: skip

    header = (*CONSOLE_HEADER, *(title for _, title in asked))
    return Export("consoles", rows, _stream(header, stmt, to_row))


# ---------------------------------------------------------------- visits

VISIT_HEADER = (
    "Date (IST)", "Type", "Outcome", "Console", "Hospital", "City", "Engineer", "Entry method",
    "Reason for manual entry", "Distance (m)", "GPS accuracy (m)", "Latitude", "Longitude",
    "Floor", "Room", "Condition", "Problems",
)  # fmt: skip


def problems(validation: dict[str, Any]) -> str:
    return " | ".join(
        str(r["message"])
        for r in validation.get("rules", [])
        if r.get("result") != "pass" and r.get("message")
    )


async def visit_export(db: AsyncSession, filters: visits.VisitFilters, sort: str | None) -> Export:
    rows = await _rows_or_refuse(db, visits._filtered(select(func.count(Visit.id)), filters))
    stmt = apply_sort(
        visits._filtered(
            cast(
                "Select[Any]",
                select(Visit, Asset.serial_number, Hospital.name, Hospital.city, User.full_name)
                .select_from(Visit)
                .outerjoin(Asset, Asset.id == Visit.asset_id)
                .outerjoin(Hospital, Hospital.id == Asset.hospital_id)
                .outerjoin(User, User.id == Visit.user_id),
            ),
            filters,
        ),
        sort, visits._SORT, "-created", Visit.id,
    )  # fmt: skip

    asked = _questions(await extra_fields.definitions(db), None)

    def to_row(r: Sequence[Any]) -> Sequence[Cell]:
        v: Visit = r[0]
        return (
            v.created_at, label(v.type), label(v.status), r[1], r[2], r[3], r[4],
            label(v.entry_method), v.manual_reason, v.distance_m, v.gps_accuracy_m, v.lat, v.lng,
            v.floor, v.room, label(v.condition), problems(v.validation),
            *(_answer(v.extra, key) for key, _ in asked),
        )  # fmt: skip

    header = (*VISIT_HEADER, *(title for _, title in asked))
    return Export("visits", rows, _stream(header, stmt, to_row))


# ---------------------------------------------------------------- alerts

ALERT_HEADER = (
    "Raised (IST)", "Last updated (IST)", "Type", "Severity", "Status", "Console", "Hospital",
    "Engineer", "Assigned to", "Title", "Message", "Occurrences", "Closed (IST)", "Closing note",
)  # fmt: skip


async def alert_export(db: AsyncSession, filters: alerts.AlertFilters) -> Export:
    rows = await _rows_or_refuse(db, alerts._filtered(select(func.count(Alert.id)), filters))
    # Aliases: the list filter may join Asset itself (search by serial).
    # Engineer: the person the alert is about, else whoever made the visit that raised it.
    console, visit = aliased(Asset), aliased(Visit)
    subject, assignee = aliased(User), aliased(User)
    rank = case((Alert.severity == AlertSeverity.EXCEPTION, 0), else_=1)
    stmt = (
        alerts._filtered(
            cast(
                "Select[Any]",
                select(Alert, console.serial_number, Hospital.name, subject.full_name,
                       assignee.full_name)
                .select_from(Alert)
                .outerjoin(console, console.id == Alert.asset_id)
                .outerjoin(Hospital, Hospital.id == console.hospital_id)
                .outerjoin(visit, visit.id == Alert.visit_id)
                .outerjoin(
                    subject, subject.id == func.coalesce(Alert.subject_user_id, visit.user_id)
                )
                .outerjoin(assignee, assignee.id == Alert.assignee_id),
            ),
            filters,
        )
        .order_by(rank, Alert.updated_at.desc(), Alert.id)
    )  # fmt: skip

    def to_row(r: Sequence[Any]) -> Sequence[Cell]:
        a: Alert = r[0]
        return (
            a.created_at, a.updated_at, label(a.type), label(a.severity), label(a.status), r[1],
            r[2], r[3], r[4], a.title, a.message, int(a.details.get("count", 1)), a.resolved_at,
            a.resolution_note,
        )  # fmt: skip

    return Export("alerts", rows, _stream(ALERT_HEADER, stmt, to_row))
