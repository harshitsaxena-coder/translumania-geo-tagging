"""Alert lifecycle (E11-8): list, detail with evidence, acknowledge, assign, resolve, dismiss.

Administrators act; viewers read. Every action is audited in the same transaction. Two
resolutions also correct the console's master record, which visits never change on their own:

- ``accept_change`` (floor/room change): the visited floor/room become the record;
- ``approve_relocation`` (location mismatch): the engineer's position becomes the recorded one.

When a console's last open alert is closed, the console becomes VERIFIED as of its latest visit.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.logging import get_logger
from app.core.rules import verification_rules
from app.core.schemas import Page, PageParams
from app.core.storage import Storage
from app.models import Alert, Asset, User, Visit, VisitImage
from app.models.enums import (
    AlertSeverity,
    AlertStatus,
    AlertType,
    AssetStatus,
    Role,
)
from app.modules.alerts.generation import OPEN_STATUSES
from app.modules.alerts.schemas import (
    AlertAction,
    AlertAsset,
    AlertDetail,
    AlertOut,
    AlertSummary,
    AssetRecord,
    AssignRequest,
    DismissRequest,
    EvidencePhoto,
    ResolveRequest,
    UserRef,
    VisitEvidence,
)
from app.modules.audit import service as audit
from app.modules.visits.schemas import RuleResultOut

logger = get_logger("alerts")


# ---------------------------------------------------------------- reading


@dataclass(frozen=True, slots=True)
class AlertFilters:
    status: AlertStatus | None = None
    open_only: bool = True  # OPEN/ACKNOWLEDGED only, when no status is given
    type_: AlertType | None = None
    severity: AlertSeverity | None = None
    asset_id: uuid.UUID | None = None
    assignee_id: uuid.UUID | None = None
    q: str | None = None


def _filtered(stmt: Select[Any], f: AlertFilters) -> Select[Any]:
    if f.status is not None:
        stmt = stmt.where(Alert.status == f.status)
    elif f.open_only:
        stmt = stmt.where(Alert.status.in_(OPEN_STATUSES))
    if f.type_ is not None:
        stmt = stmt.where(Alert.type == f.type_)
    if f.severity is not None:
        stmt = stmt.where(Alert.severity == f.severity)
    if f.asset_id is not None:
        stmt = stmt.where(Alert.asset_id == f.asset_id)
    if f.assignee_id is not None:
        stmt = stmt.where(Alert.assignee_id == f.assignee_id)
    if f.q and f.q.strip():
        term = "%" + f.q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.outerjoin(Asset, Asset.id == Alert.asset_id).where(
            or_(Asset.serial_number.ilike(term), Alert.title.ilike(term),
                Alert.message.ilike(term))
        )  # fmt: skip
    return stmt


async def _users(db: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, UserRef]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = (await db.execute(select(User).where(User.id.in_(wanted)))).scalars()
    return {u.id: UserRef.model_validate(u) for u in rows}


async def _assets(db: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, Asset]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = (
        await db.execute(
            select(Asset).options(selectinload(Asset.hospital)).where(Asset.id.in_(wanted))
        )
    ).scalars()
    return {a.id: a for a in rows}


def _out(alert: Alert, assets: dict[uuid.UUID, Asset], users: dict[uuid.UUID, UserRef]) -> AlertOut:
    asset = assets.get(alert.asset_id) if alert.asset_id else None
    return AlertOut(
        id=alert.id, type=alert.type, severity=alert.severity, status=alert.status,
        title=alert.title, message=alert.message, created_at=alert.created_at,
        updated_at=alert.updated_at,
        asset=AlertAsset.model_validate(asset) if asset else None,
        subject_user=users.get(alert.subject_user_id) if alert.subject_user_id else None,
        assignee=users.get(alert.assignee_id) if alert.assignee_id else None,
        occurrences=int(alert.details.get("count", 1)),
    )  # fmt: skip


async def list_alerts(db: AsyncSession, page: PageParams, filters: AlertFilters) -> Page[AlertOut]:
    total = int(await db.scalar(_filtered(select(func.count(Alert.id)), filters)) or 0)
    # Exceptions first, then the most recently updated.
    rank = case((Alert.severity == AlertSeverity.EXCEPTION, 0), else_=1)
    alerts = (
        await db.execute(
            _filtered(select(Alert), filters)
            .order_by(rank, Alert.updated_at.desc())
            .limit(page.limit)
            .offset(page.offset)
        )
    ).scalars().all()  # fmt: skip
    assets = await _assets(db, {a.asset_id for a in alerts})
    users = await _users(db, {a.subject_user_id for a in alerts} | {a.assignee_id for a in alerts})
    return Page[AlertOut](
        items=[_out(a, assets, users) for a in alerts],
        total=total, limit=page.limit, offset=page.offset,
    )  # fmt: skip


async def summary(db: AsyncSession) -> AlertSummary:
    open_ = Alert.status.in_(OPEN_STATUSES)
    total = int(await db.scalar(select(func.count(Alert.id)).where(open_)) or 0)
    exceptions = int(
        await db.scalar(
            select(func.count(Alert.id)).where(open_, Alert.severity == AlertSeverity.EXCEPTION)
        )
        or 0
    )
    return AlertSummary(open=total, exceptions=exceptions)


def _location_change(visit: Visit | None) -> bool:
    if visit is None:
        return False
    return any(
        r.get("rule") == "location_change" and r.get("result") != "pass"
        for r in visit.validation.get("rules", [])
    )


def _actions(alert: Alert, user: User, visit: Visit | None) -> list[AlertAction]:
    if user.role != Role.ADMIN or alert.status not in OPEN_STATUSES:
        return []
    actions: list[AlertAction] = []
    if alert.status == AlertStatus.OPEN:
        actions.append("acknowledge")
    actions.append("assign")
    if alert.type == AlertType.DATA_MISMATCH and alert.asset_id and _location_change(visit):
        actions.append("accept_change")
    if (
        alert.type == AlertType.LOCATION_MISMATCH
        and alert.asset_id
        and visit is not None
        and visit.lat is not None
        and visit.lng is not None
    ):
        actions.append("approve_relocation")
    actions += ["resolve", "dismiss"]
    return actions


async def _evidence(
    db: AsyncSession, storage: Storage, visit: Visit, users: dict[uuid.UUID, UserRef]
) -> VisitEvidence:
    images = (
        await db.execute(
            select(VisitImage).where(VisitImage.visit_id == visit.id).order_by(VisitImage.kind)
        )
    ).scalars()
    return VisitEvidence(
        id=visit.id, type=visit.type, created_at=visit.created_at,
        entry_method=visit.entry_method, manual_reason=visit.manual_reason,
        engineer=users.get(visit.user_id) if visit.user_id else None,
        lat=visit.lat, lng=visit.lng, gps_accuracy_m=visit.gps_accuracy_m,
        distance_m=visit.distance_m, floor=visit.floor, room=visit.room,
        exact_location=visit.exact_location, condition=visit.condition,
        observations=visit.observations,
        results=[
            RuleResultOut(rule=r["rule"], result=r["result"], message=r["message"])
            for r in visit.validation.get("rules", [])
        ],
        photos=[EvidencePhoto(kind=i.kind, url=storage.presign_get(i.storage_key)) for i in images],
    )  # fmt: skip


async def _alert(db: AsyncSession, alert_id: uuid.UUID, *, lock: bool = False) -> Alert:
    stmt = select(Alert).where(Alert.id == alert_id)
    if lock:
        stmt = stmt.with_for_update()
    alert = (await db.execute(stmt)).scalar_one_or_none()
    if alert is None:
        raise NotFoundError("Alert not found", code="alert_not_found")
    return alert


async def get_alert(
    db: AsyncSession, storage: Storage, alert_id: uuid.UUID, user: User
) -> AlertDetail:
    alert = await _alert(db, alert_id)
    visit = await db.get(Visit, alert.visit_id) if alert.visit_id else None
    assets = await _assets(db, {alert.asset_id})
    users = await _users(
        db,
        {alert.subject_user_id, alert.assignee_id, alert.resolved_by_id,
         visit.user_id if visit else None},
    )  # fmt: skip
    asset = assets.get(alert.asset_id) if alert.asset_id else None
    base = _out(alert, assets, users)
    return AlertDetail(
        **base.model_dump(),
        details=alert.details,
        resolution_note=alert.resolution_note,
        resolved_at=alert.resolved_at,
        resolved_by=users.get(alert.resolved_by_id) if alert.resolved_by_id else None,
        visit=await _evidence(db, storage, visit, users) if visit else None,
        record=AssetRecord(
            floor=asset.floor,
            room=asset.room,
            exact_location=asset.exact_location,
            baseline_lat=asset.baseline_lat,
            baseline_lng=asset.baseline_lng,
            geofence_radius_m=asset.geofence_radius_m,
            effective_radius_m=float(
                asset.geofence_radius_m or (await verification_rules(db)).default_radius_m
            ),
        )
        if asset
        else None,
        actions=_actions(alert, user, visit),
    )


# ---------------------------------------------------------------- actions


def _require_open(alert: Alert) -> None:
    if alert.status not in OPEN_STATUSES:
        raise ConflictError("This alert is already closed", code="alert_closed")


async def acknowledge(
    db: AsyncSession, storage: Storage, alert_id: uuid.UUID, user: User, ip: str | None
) -> AlertDetail:
    alert = await _alert(db, alert_id, lock=True)
    _require_open(alert)
    if alert.status == AlertStatus.OPEN:
        alert.status = AlertStatus.ACKNOWLEDGED
        audit.record(
            db, action="alert.acknowledged", entity_type="alert", entity_id=alert.id,
            actor_id=user.id, ip=ip, before={"status": "OPEN"}, after={"status": "ACKNOWLEDGED"},
        )  # fmt: skip
        await db.commit()
        logger.info(
            "alert acknowledged", extra={"alert_id": str(alert.id), "user_id": str(user.id)}
        )
    return await get_alert(db, storage, alert_id, user)


async def assign(
    db: AsyncSession,
    storage: Storage,
    alert_id: uuid.UUID,
    body: AssignRequest,
    user: User,
    ip: str | None,
) -> AlertDetail:
    alert = await _alert(db, alert_id, lock=True)
    _require_open(alert)
    if body.assignee_id is not None:
        assignee = await db.get(User, body.assignee_id)
        if assignee is None or not assignee.is_active or assignee.role != Role.ADMIN:
            raise ValidationFailedError(
                "Request validation failed",
                details=[{"field": "assignee_id", "message": "Choose an active administrator"}],
            )
    before = str(alert.assignee_id) if alert.assignee_id else None
    alert.assignee_id = body.assignee_id
    audit.record(
        db, action="alert.assigned", entity_type="alert", entity_id=alert.id, actor_id=user.id,
        ip=ip, before={"assignee_id": before},
        after={"assignee_id": str(body.assignee_id) if body.assignee_id else None},
    )  # fmt: skip
    await db.commit()
    logger.info("alert assigned", extra={"alert_id": str(alert.id), "user_id": str(user.id)})
    return await get_alert(db, storage, alert_id, user)


async def _apply_resolution(
    db: AsyncSession, alert: Alert, action: str, user: User, ip: str | None
) -> None:
    if action == "none":
        return
    visit = await db.get(Visit, alert.visit_id) if alert.visit_id else None
    asset = await db.get(Asset, alert.asset_id, with_for_update=True) if alert.asset_id else None
    allowed = _actions(alert, user, visit)
    if action not in allowed or asset is None or visit is None:
        raise ConflictError(
            "This action isn't available for this alert", code="action_not_available"
        )
    before: dict[str, Any]
    if action == "accept_change":
        before = {"floor": asset.floor, "room": asset.room}
        asset.floor, asset.room = visit.floor, visit.room
        after: dict[str, Any] = {"floor": asset.floor, "room": asset.room}
    else:  # approve_relocation
        before = {"baseline_lat": asset.baseline_lat, "baseline_lng": asset.baseline_lng}
        asset.baseline_lat, asset.baseline_lng = visit.lat, visit.lng
        after = {"baseline_lat": asset.baseline_lat, "baseline_lng": asset.baseline_lng}
    audit.record(
        db, action="asset.updated", entity_type="asset", entity_id=asset.id, actor_id=user.id,
        ip=ip, before=before,
        after={**after, "via": "alert", "alert_id": str(alert.id), "visit_id": str(visit.id)},
    )  # fmt: skip


async def _verify_if_clear(
    db: AsyncSession, alert: Alert, user: User, ip: str | None, now: datetime
) -> None:
    """The console becomes VERIFIED when its last open alert is closed."""
    if alert.asset_id is None:
        return
    asset = await db.get(Asset, alert.asset_id, with_for_update=True)
    if asset is None or asset.status not in (AssetStatus.NEEDS_REVIEW, AssetStatus.EXCEPTION):
        return
    still_open = await db.scalar(
        select(func.count(Alert.id)).where(
            Alert.asset_id == asset.id, Alert.status.in_(OPEN_STATUSES), Alert.id != alert.id
        )
    )
    if still_open:
        return
    before = asset.status
    asset.status = AssetStatus.VERIFIED
    asset.last_verified_at = asset.last_visit_at or now
    audit.record(
        db, action="asset.status_changed", entity_type="asset", entity_id=asset.id,
        actor_id=user.id, ip=ip, before={"status": before.value},
        after={"status": "VERIFIED", "alert_id": str(alert.id)},
    )  # fmt: skip


async def close(
    db: AsyncSession,
    storage: Storage,
    alert_id: uuid.UUID,
    body: ResolveRequest | DismissRequest,
    user: User,
    ip: str | None,
) -> AlertDetail:
    """Resolve (optionally correcting the console's record) or dismiss, with a note."""
    alert = await _alert(db, alert_id, lock=True)
    _require_open(alert)
    action = body.action if isinstance(body, ResolveRequest) else "none"
    await _apply_resolution(db, alert, action, user, ip)
    now = datetime.now(UTC)
    before = alert.status
    alert.status = (
        AlertStatus.RESOLVED if isinstance(body, ResolveRequest) else AlertStatus.DISMISSED
    )
    alert.resolution_note = body.note
    alert.resolved_by_id = user.id
    alert.resolved_at = now
    audit.record(
        db, action=f"alert.{alert.status.value.lower()}", entity_type="alert",
        entity_id=alert.id, actor_id=user.id, ip=ip, before={"status": before.value},
        after={"status": alert.status.value, "action": action},
    )  # fmt: skip
    await _verify_if_clear(db, alert, user, ip, now)
    await db.commit()
    logger.info(
        "alert closed",
        extra={"alert_id": str(alert.id), "status": alert.status.value, "action": action,
               "user_id": str(user.id)},
    )  # fmt: skip
    return await get_alert(db, storage, alert_id, user)
