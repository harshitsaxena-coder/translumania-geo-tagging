"""Hospitals (task E8-5): field picker search, field-created pending hospitals, admin approval.

The client's master list is imported by admins (E12-12). Field staff can add a hospital that is
missing during a registration; it is ``PENDING_REVIEW`` (visible to its creator and admins) until
an admin approves or corrects it.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Float, and_, cast, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.errors import ConflictError, NotFoundError
from app.core.logging import get_logger
from app.core.schemas import Page, PageParams
from app.models import Hospital, User
from app.models.enums import HospitalStatus, Role
from app.modules.audit import service as audit
from app.modules.hospitals.schemas import HospitalCreate, HospitalOut, HospitalUpdate

logger = get_logger("hospitals")

EARTH_RADIUS_M = 6_371_000.0
_FIELDS = ("name", "city", "state", "pincode", "address", "lat", "lng", "region", "status")


def distance_m(lat: float, lng: float) -> ColumnElement[float]:
    """Great-circle (haversine) distance in metres from (lat, lng) to the hospital, in SQL."""
    dlat = func.radians(Hospital.lat - lat) / 2
    dlng = func.radians(Hospital.lng - lng) / 2
    a = func.power(func.sin(dlat), 2) + func.cos(func.radians(lat)) * func.cos(
        func.radians(Hospital.lat)
    ) * func.power(func.sin(dlng), 2)
    return cast(2 * EARTH_RADIUS_M * func.asin(func.sqrt(a)), Float)


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _visible_to(user: User) -> ColumnElement[bool]:
    if user.role in (Role.ADMIN, Role.VIEWER):
        return Hospital.id.is_not(None)  # everything
    return or_(
        Hospital.status == HospitalStatus.ACTIVE,
        and_(Hospital.status == HospitalStatus.PENDING_REVIEW, Hospital.created_by_id == user.id),
    )


def _snapshot(h: Hospital) -> dict[str, Any]:
    return {f: (v.value if isinstance(v := getattr(h, f), HospitalStatus) else v) for f in _FIELDS}


async def search(
    db: AsyncSession,
    user: User,
    page: PageParams,
    q: str | None,
    lat: float | None,
    lng: float | None,
    status: HospitalStatus | None,
) -> Page[HospitalOut]:
    filters: list[ColumnElement[bool]] = [_visible_to(user)]
    if status is not None:
        filters.append(Hospital.status == status)
    if q:
        pattern = f"%{_escape_like(q.strip().lower())}%"
        filters.append(
            or_(
                func.lower(Hospital.name).like(pattern, escape="\\"),
                func.lower(Hospital.city).like(pattern, escape="\\"),
            )
        )
    total = (
        await db.execute(select(func.count()).select_from(Hospital).where(*filters))
    ).scalar_one()
    near = lat is not None and lng is not None
    dist = distance_m(lat, lng) if near else None  # type: ignore[arg-type]
    columns = [Hospital, dist.label("distance_m")] if dist is not None else [Hospital]
    stmt = select(*columns).where(*filters)
    if dist is not None:
        stmt = stmt.order_by(Hospital.lat.is_(None), dist, Hospital.name)  # nearest first
    else:
        stmt = stmt.order_by(Hospital.name, Hospital.city)
    rows = (await db.execute(stmt.limit(page.limit).offset(page.offset))).all()
    items = []
    for row in rows:
        out = HospitalOut.model_validate(row[0])
        if dist is not None and row[1] is not None:
            out.distance_m = round(float(row[1]), 1)
        items.append(out)
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


async def create(db: AsyncSession, data: HospitalCreate, user: User, ip: str | None) -> HospitalOut:
    status = HospitalStatus.ACTIVE if user.role == Role.ADMIN else HospitalStatus.PENDING_REVIEW
    hospital = Hospital(
        id=uuid.uuid4(),
        name=data.name.strip(),
        city=data.city.strip(),
        state=data.state,
        address=data.address,
        lat=data.lat if data.lng is not None else None,
        lng=data.lng if data.lat is not None else None,
        status=status,
        created_by_id=user.id,
    )
    db.add(hospital)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        existing = (
            await db.execute(
                select(Hospital).where(
                    func.lower(Hospital.name) == data.name.strip().lower(),
                    func.lower(Hospital.city) == data.city.strip().lower(),
                )
            )
        ).scalar_one()
        raise ConflictError(
            "This hospital is already in the list",
            code="hospital_exists",
            details={"hospital": HospitalOut.model_validate(existing).model_dump(mode="json")},
        ) from None
    audit.record(
        db, action="hospital.created", entity_type="hospital", entity_id=hospital.id,
        actor_id=user.id, ip=ip, after=_snapshot(hospital),
    )  # fmt: skip
    await db.commit()
    logger.info(
        "hospital created",
        extra={"hospital_id": str(hospital.id), "status": status.value, "actor_id": str(user.id)},
    )
    return HospitalOut.model_validate(hospital)


async def update(
    db: AsyncSession, hospital_id: uuid.UUID, data: HospitalUpdate, admin: User, ip: str | None
) -> HospitalOut:
    hospital = await db.get(Hospital, hospital_id, with_for_update=True)
    if hospital is None:
        raise NotFoundError("Hospital not found", code="hospital_not_found")
    before = _snapshot(hospital)
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is not None or field in ("state", "pincode", "address", "region", "lat", "lng"):
            setattr(hospital, field, value)
    if (hospital.lat is None) != (hospital.lng is None):
        hospital.lat = hospital.lng = None  # coordinates come in pairs
    old, new = audit.diff(before, _snapshot(hospital))
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise ConflictError(
            "Another hospital has this name and city", code="hospital_exists"
        ) from None
    if new:
        approved = old.get("status") == "PENDING_REVIEW" and new.get("status") == "ACTIVE"
        audit.record(
            db, action="hospital.approved" if approved else "hospital.updated",
            entity_type="hospital", entity_id=hospital.id, actor_id=admin.id, ip=ip,
            before=old, after=new,
        )  # fmt: skip
    await db.commit()
    logger.info("hospital updated", extra={"hospital_id": str(hospital.id), "fields": sorted(new)})
    return HospitalOut.model_validate(hospital)
