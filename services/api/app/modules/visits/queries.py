"""Reading visits for the dashboard (E12-3): list with filters, and the shared row shape used by
the console history and the Overview's recent visits."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from pydantic import Field
from sqlalchemy import Select, SQLColumnExpression, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import extra_fields
from app.core.extra_fields import ExtraAnswer
from app.core.schemas import ApiModel, Page, PageParams
from app.core.sorting import apply_sort
from app.core.storage import Storage
from app.models import Asset, Hospital, User, Visit, VisitImage
from app.models.enums import Condition, EntryMethod, ImageKind, VisitStatus, VisitType


class UserBrief(ApiModel):
    id: uuid.UUID
    full_name: str


class HospitalBrief(ApiModel):
    id: uuid.UUID
    name: str
    city: str
    region: str | None


class VisitConsole(ApiModel):
    id: uuid.UUID
    serial_number: str
    hospital: HospitalBrief | None


class VisitPhoto(ApiModel):
    kind: ImageKind
    url: str  # short-lived, same-origin


class VisitRow(ApiModel):
    id: uuid.UUID
    type: VisitType
    created_at: datetime
    status: VisitStatus
    entry_method: EntryMethod
    manual_reason: str | None
    console: VisitConsole | None
    engineer: UserBrief | None
    lat: float | None  # where the visit was made (admin/viewer only)
    lng: float | None
    distance_m: float | None
    gps_accuracy_m: float | None
    floor: str | None
    room: str | None
    condition: Condition | None
    problems: list[str]  # plain-language reasons for review/exception
    photos: list[VisitPhoto] = Field(default_factory=list)
    extra: list[ExtraAnswer] = Field(default_factory=list)  # extra-question answers (E12-15)


async def visit_rows(
    db: AsyncSession, visits: list[Visit], storage: Storage | None = None
) -> list[VisitRow]:
    """Rows for these visits with consoles and engineers loaded in two queries (photos optional)."""
    asset_ids = {v.asset_id for v in visits}
    user_ids = {v.user_id for v in visits if v.user_id}
    assets = (
        {
            a.id: a
            for a in (await db.execute(select(Asset).where(Asset.id.in_(asset_ids)))).scalars()
        }
        if asset_ids
        else {}
    )
    hospital_ids = {a.hospital_id for a in assets.values() if a.hospital_id}
    hospitals = (
        {
            h.id: HospitalBrief.model_validate(h)
            for h in (
                await db.execute(select(Hospital).where(Hospital.id.in_(hospital_ids)))
            ).scalars()
        }
        if hospital_ids
        else {}
    )
    users = (
        {
            u.id: UserBrief.model_validate(u)
            for u in (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars()
        }
        if user_ids
        else {}
    )
    photos: dict[uuid.UUID, list[VisitPhoto]] = {}
    if storage is not None and visits:
        images = (
            await db.execute(
                select(VisitImage)
                .where(VisitImage.visit_id.in_([v.id for v in visits]))
                .order_by(VisitImage.kind)
            )
        ).scalars()
        for image in images:
            if image.visit_id is not None:
                photos.setdefault(image.visit_id, []).append(
                    VisitPhoto(kind=image.kind, url=storage.presign_get(image.storage_key))
                )
    defs = await extra_fields.definitions(db) if any(v.extra for v in visits) else []
    rows = []
    for v in visits:
        asset = assets.get(v.asset_id)
        rows.append(
            VisitRow(
                id=v.id,
                type=v.type,
                created_at=v.created_at,
                status=v.status,
                entry_method=v.entry_method,
                manual_reason=v.manual_reason,
                console=VisitConsole(
                    id=asset.id,
                    serial_number=asset.serial_number,
                    hospital=hospitals.get(asset.hospital_id) if asset.hospital_id else None,
                )
                if asset
                else None,
                engineer=users.get(v.user_id) if v.user_id else None,
                lat=v.lat,
                lng=v.lng,
                distance_m=v.distance_m,
                gps_accuracy_m=v.gps_accuracy_m,
                floor=v.floor,
                room=v.room,
                condition=v.condition,
                problems=[
                    r["message"]
                    for r in v.validation.get("rules", [])
                    if r.get("result") != "pass" and r.get("message")
                ],
                photos=photos.get(v.id, []),
                extra=extra_fields.labelled(defs, v.extra),
            )
        )
    return rows


@dataclass(frozen=True, slots=True)
class VisitFilters:
    status: VisitStatus | None = None
    type_: VisitType | None = None
    entry_method: EntryMethod | None = None
    user_id: uuid.UUID | None = None
    asset_id: uuid.UUID | None = None
    date_from: date | None = None
    date_to: date | None = None  # inclusive


def _filtered(stmt: Select[Any], f: VisitFilters) -> Select[Any]:
    if f.status is not None:
        stmt = stmt.where(Visit.status == f.status)
    if f.type_ is not None:
        stmt = stmt.where(Visit.type == f.type_)
    if f.entry_method is not None:
        stmt = stmt.where(Visit.entry_method == f.entry_method)
    if f.user_id is not None:
        stmt = stmt.where(Visit.user_id == f.user_id)
    if f.asset_id is not None:
        stmt = stmt.where(Visit.asset_id == f.asset_id)
    if f.date_from is not None:
        stmt = stmt.where(Visit.created_at >= datetime.combine(f.date_from, time.min, UTC))
    if f.date_to is not None:
        end = datetime.combine(f.date_to, time.min, UTC) + timedelta(days=1)
        stmt = stmt.where(Visit.created_at < end)
    return stmt


_SORT: dict[str, SQLColumnExpression[Any]] = {
    "created": Visit.created_at,
    "status": Visit.status,
    "distance": Visit.distance_m,
}


async def list_visits(
    db: AsyncSession,
    page: PageParams,
    filters: VisitFilters,
    sort: str | None = None,
    storage: Storage | None = None,
) -> Page[VisitRow]:
    total = int(await db.scalar(_filtered(select(func.count(Visit.id)), filters)) or 0)
    stmt = apply_sort(_filtered(select(Visit), filters), sort, _SORT, "-created", Visit.id)
    visits = list((await db.execute(stmt.limit(page.limit).offset(page.offset))).scalars())
    return Page[VisitRow](
        items=await visit_rows(db, visits, storage),
        total=total,
        limit=page.limit,
        offset=page.offset,
    )
