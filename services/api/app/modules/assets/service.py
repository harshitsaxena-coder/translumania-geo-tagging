"""Consoles for the admin dashboard (E12-2, E12-8).

Reading: list with search/filters/sort (open-alert count, overdue flag and active tag computed in
SQL), detail, visit history (with photos) and the console's audit trail. Writing (admin only):
correct the record (hospital, floor, room, exact location, geo-fence radius) and retire a console
(its open alerts are dismissed with the reason; its tag no longer verifies). Every change is
audited in the same transaction.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Select, SQLColumnExpression, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import extra_fields
from app.core.errors import ConflictError, NotFoundError
from app.core.logging import get_logger
from app.core.rules import VerificationRules, verification_rules
from app.core.schemas import Page, PageParams
from app.core.sorting import apply_sort
from app.core.storage import Storage
from app.models import Alert, Asset, AuditLog, Hospital, NfcTag, User, Visit
from app.models.enums import AlertStatus, AssetStatus, TagStatus
from app.modules.alerts.generation import OPEN_STATUSES
from app.modules.assets.schemas import (
    AssetDetail,
    AssetRow,
    AssetUpdate,
    AuditEntry,
    MapPoint,
    MapPoints,
    RetireRequest,
    TagBrief,
)
from app.modules.audit import service as audit
from app.modules.visits.queries import HospitalBrief, UserBrief, VisitRow, visit_rows

logger = get_logger("assets")

_open_alerts = (
    select(func.count(Alert.id))
    .where(Alert.asset_id == Asset.id, Alert.status.in_(OPEN_STATUSES))
    .correlate(Asset)
    .scalar_subquery()
)
_active_tag = (
    select(NfcTag.code)
    .where(NfcTag.asset_id == Asset.id, NfcTag.status == TagStatus.ACTIVE)
    .correlate(Asset)
    .limit(1)
    .scalar_subquery()
)
_last_seen = func.coalesce(Asset.last_visit_at, Asset.created_at)


@dataclass(frozen=True, slots=True)
class AssetFilters:
    q: str | None = None  # serial, hospital name or city
    status: AssetStatus | None = None  # RETIRED consoles are hidden unless asked for
    hospital_id: uuid.UUID | None = None
    region: str | None = None
    overdue: bool | None = None
    tagged: bool | None = None  # False: consoles waiting for a tag ("tag to be fitted", E10-6)


def _filtered(stmt: Select[Any], f: AssetFilters, cutoff: datetime) -> Select[Any]:
    stmt = stmt.outerjoin(Hospital, Hospital.id == Asset.hospital_id)
    if f.status is not None:
        stmt = stmt.where(Asset.status == f.status)
    else:
        stmt = stmt.where(Asset.status != AssetStatus.RETIRED)
    if f.hospital_id is not None:
        stmt = stmt.where(Asset.hospital_id == f.hospital_id)
    if f.region:
        stmt = stmt.where(Hospital.region == f.region)
    if f.overdue is not None:
        overdue = and_(Asset.status != AssetStatus.RETIRED, _last_seen < cutoff)
        stmt = stmt.where(overdue if f.overdue else ~overdue)
    if f.tagged is not None:
        stmt = stmt.where(_active_tag.is_not(None) if f.tagged else _active_tag.is_(None))
    if f.q and f.q.strip():
        term = "%" + f.q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(
            or_(
                Asset.serial_number.ilike(term),
                Hospital.name.ilike(term),
                Hospital.city.ilike(term),
            )
        )
    return stmt


_SORT: dict[str, SQLColumnExpression[Any]] = {
    "serial": Asset.serial_number,
    "status": Asset.status,
    "hospital": Hospital.name,
    "last_verified": Asset.last_verified_at,
    "last_visit": Asset.last_visit_at,
    "registered": Asset.created_at,
    "alerts": _open_alerts,
}


def _cutoff(rules: VerificationRules, now: datetime) -> datetime:
    return now - timedelta(days=rules.overdue_after_days)


async def _hospitals(
    db: AsyncSession, ids: set[uuid.UUID | None]
) -> dict[uuid.UUID, HospitalBrief]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = (await db.execute(select(Hospital).where(Hospital.id.in_(wanted)))).scalars()
    return {h.id: HospitalBrief.model_validate(h) for h in rows}


def _row(
    asset: Asset,
    alerts: int,
    tag: str | None,
    hospitals: dict[uuid.UUID, HospitalBrief],
    cutoff: datetime,
) -> AssetRow:
    seen = asset.last_visit_at or asset.created_at
    return AssetRow(
        id=asset.id,
        serial_number=asset.serial_number,
        ref_number=asset.ref_number,
        model=asset.model,
        status=asset.status,
        hospital=hospitals.get(asset.hospital_id) if asset.hospital_id else None,
        floor=asset.floor,
        room=asset.room,
        last_visit_at=asset.last_visit_at,
        last_verified_at=asset.last_verified_at,
        open_alerts=int(alerts or 0),
        overdue=asset.status != AssetStatus.RETIRED and seen < cutoff,
        tag_code=tag,
    )


async def list_assets(
    db: AsyncSession, page: PageParams, filters: AssetFilters, sort: str | None
) -> Page[AssetRow]:
    cutoff = _cutoff(await verification_rules(db), datetime.now(UTC))
    total = int(await db.scalar(_filtered(select(func.count(Asset.id)), filters, cutoff)) or 0)
    stmt = apply_sort(
        _filtered(select(Asset, _open_alerts, _active_tag), filters, cutoff),
        sort,
        _SORT,
        "serial",
        Asset.id,
    )
    rows = (await db.execute(stmt.limit(page.limit).offset(page.offset))).all()
    hospitals = await _hospitals(db, {r[0].hospital_id for r in rows})
    return Page[AssetRow](
        items=[_row(a, n, t, hospitals, cutoff) for a, n, t in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


MAP_LIMIT = 5_000


async def map_points(db: AsyncSession, filters: AssetFilters) -> MapPoints:
    """Every console with a recorded position, for the dashboard map (same filters as the list)."""
    cutoff = _cutoff(await verification_rules(db), datetime.now(UTC))
    positioned = and_(Asset.baseline_lat.is_not(None), Asset.baseline_lng.is_not(None))
    total = int(
        await db.scalar(_filtered(select(func.count(Asset.id)), filters, cutoff).where(positioned))
        or 0
    )
    rows = (
        await db.execute(
            _filtered(select(Asset, _open_alerts, Hospital.name), filters, cutoff)
            .where(positioned)
            .order_by(Asset.id)
            .limit(MAP_LIMIT)
        )
    ).all()
    items = []
    for asset, alerts, hospital_name in rows:
        seen = asset.last_visit_at or asset.created_at
        items.append(
            MapPoint(
                id=asset.id,
                serial_number=asset.serial_number,
                status=asset.status,
                lat=float(asset.baseline_lat),
                lng=float(asset.baseline_lng),
                overdue=asset.status != AssetStatus.RETIRED and seen < cutoff,
                open_alerts=int(alerts or 0),
                hospital_name=hospital_name,
            )
        )
    return MapPoints(items=items, total=total, truncated=total > MAP_LIMIT)


async def _asset(db: AsyncSession, asset_id: uuid.UUID, *, lock: bool = False) -> Asset:
    # populate_existing: values the database set on commit (updated_at) are re-read, never
    # lazy-loaded (async sessions can't lazy-load).
    asset = await db.get(Asset, asset_id, with_for_update=lock, populate_existing=True)
    if asset is None:
        raise NotFoundError("Console not found", code="asset_not_found")
    return asset


async def get_asset(db: AsyncSession, asset_id: uuid.UUID) -> AssetDetail:
    asset = await _asset(db, asset_id)
    rules = await verification_rules(db)
    cutoff = _cutoff(rules, datetime.now(UTC))
    alerts = await db.scalar(
        select(func.count(Alert.id)).where(
            Alert.asset_id == asset.id, Alert.status.in_(OPEN_STATUSES)
        )
    )
    tags = list(
        (
            await db.execute(
                select(NfcTag).where(NfcTag.asset_id == asset.id).order_by(NfcTag.created_at.desc())
            )
        ).scalars()
    )
    active = next((t.code for t in tags if t.status == TagStatus.ACTIVE), None)
    hospitals = await _hospitals(db, {asset.hospital_id})
    row = _row(asset, alerts or 0, active, hospitals, cutoff)
    registered_by = await db.get(User, asset.registered_by_id) if asset.registered_by_id else None
    visits_total = await db.scalar(select(func.count(Visit.id)).where(Visit.asset_id == asset.id))
    return AssetDetail(
        **row.model_dump(),
        mfg_date=asset.mfg_date,
        exact_location=asset.exact_location,
        condition=asset.condition,
        baseline_lat=asset.baseline_lat,
        baseline_lng=asset.baseline_lng,
        geofence_radius_m=asset.geofence_radius_m,
        effective_radius_m=float(asset.geofence_radius_m or rules.default_radius_m),
        registered_at=asset.registered_at,
        registered_by=UserBrief.model_validate(registered_by) if registered_by else None,
        created_at=asset.created_at,
        updated_at=asset.updated_at,
        tags=[TagBrief.model_validate(t) for t in tags],
        visits_total=int(visits_total or 0),
        extra=extra_fields.labelled(await extra_fields.definitions(db), asset.extra),
    )


async def asset_visits(
    db: AsyncSession, storage: Storage, asset_id: uuid.UUID, page: PageParams
) -> Page[VisitRow]:
    await _asset(db, asset_id)
    where = Visit.asset_id == asset_id
    total = int(await db.scalar(select(func.count(Visit.id)).where(where)) or 0)
    visits = list(
        (
            await db.execute(
                select(Visit)
                .where(where)
                .order_by(Visit.created_at.desc(), Visit.id.desc())
                .limit(page.limit)
                .offset(page.offset)
            )
        ).scalars()
    )
    return Page[VisitRow](
        items=await visit_rows(db, visits, storage),
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


async def asset_audit(db: AsyncSession, asset_id: uuid.UUID, page: PageParams) -> Page[AuditEntry]:
    await _asset(db, asset_id)
    where = and_(AuditLog.entity_type == "asset", AuditLog.entity_id == str(asset_id))
    total = int(await db.scalar(select(func.count(AuditLog.id)).where(where)) or 0)
    entries = list(
        (
            await db.execute(
                select(AuditLog)
                .where(where)
                .order_by(AuditLog.id.desc())
                .limit(page.limit)
                .offset(page.offset)
            )
        ).scalars()
    )
    actor_ids = {e.actor_id for e in entries if e.actor_id}
    actors = (
        {
            u.id: UserBrief.model_validate(u)
            for u in (await db.execute(select(User).where(User.id.in_(actor_ids)))).scalars()
        }
        if actor_ids
        else {}
    )
    return Page[AuditEntry](
        items=[
            AuditEntry(
                id=e.id,
                action=e.action,
                created_at=e.created_at,
                actor=actors.get(e.actor_id) if e.actor_id else None,
                before=e.before,
                after=e.after,
            )
            for e in entries
        ],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


async def update_asset(
    db: AsyncSession, asset_id: uuid.UUID, body: AssetUpdate, user: User, ip: str | None
) -> AssetDetail:
    asset = await _asset(db, asset_id, lock=True)
    if asset.status == AssetStatus.RETIRED:
        raise ConflictError("This console has been retired", code="asset_retired")
    if "hospital_id" in body.model_fields_set and (
        body.hospital_id is None or await db.get(Hospital, body.hospital_id) is None
    ):
        raise NotFoundError("Hospital not found", code="hospital_not_found")
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}
    for field in sorted(body.model_fields_set):
        new = getattr(body, field)
        old = getattr(asset, field)
        if new != old:
            before[field] = str(old) if isinstance(old, uuid.UUID) else old
            after[field] = str(new) if isinstance(new, uuid.UUID) else new
            setattr(asset, field, new)
    if after:
        audit.record(
            db,
            action="asset.updated",
            entity_type="asset",
            entity_id=asset.id,
            actor_id=user.id,
            ip=ip,
            before=before,
            after={**after, "via": "admin"},
        )
        await db.commit()
        logger.info(
            "asset updated",
            extra={"asset_id": str(asset.id), "fields": sorted(after), "user_id": str(user.id)},
        )
    return await get_asset(db, asset_id)


async def retire_asset(
    db: AsyncSession, asset_id: uuid.UUID, body: RetireRequest, user: User, ip: str | None
) -> AssetDetail:
    asset = await _asset(db, asset_id, lock=True)
    if asset.status == AssetStatus.RETIRED:
        raise ConflictError("This console is already retired", code="asset_retired")
    now = datetime.now(UTC)
    before = asset.status
    asset.status = AssetStatus.RETIRED
    audit.record(
        db,
        action="asset.retired",
        entity_type="asset",
        entity_id=asset.id,
        actor_id=user.id,
        ip=ip,
        before={"status": before.value},
        after={"status": "RETIRED", "reason": body.reason},
    )
    open_alerts = (
        (
            await db.execute(
                select(Alert)
                .where(Alert.asset_id == asset.id, Alert.status.in_(OPEN_STATUSES))
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    for alert in open_alerts:
        previous = alert.status
        alert.status = AlertStatus.DISMISSED
        alert.resolution_note = f"Console retired: {body.reason}"[:1000]
        alert.resolved_by_id = user.id
        alert.resolved_at = now
        audit.record(
            db,
            action="alert.dismissed",
            entity_type="alert",
            entity_id=alert.id,
            actor_id=user.id,
            ip=ip,
            before={"status": previous.value},
            after={"status": "DISMISSED", "via": "asset.retired"},
        )
    await db.commit()
    logger.info(
        "asset retired",
        extra={
            "asset_id": str(asset.id),
            "alerts_closed": len(open_alerts),
            "user_id": str(user.id),
        },
    )
    return await get_asset(db, asset_id)
