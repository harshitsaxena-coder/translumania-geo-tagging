"""Alert endpoints (E11-8): administrators act, viewers read."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.core.deps import AdminUser, SessionDep, StorageDep, require_roles
from app.core.request_info import client_ip
from app.core.schemas import Page, PageParams
from app.models import User
from app.models.enums import AlertSeverity, AlertStatus, AlertType, Role
from app.modules.alerts import service
from app.modules.alerts.schemas import (
    AlertDetail,
    AlertOut,
    AlertSummary,
    AssignRequest,
    DismissRequest,
    ResolveRequest,
)

router = APIRouter(prefix="/alerts", tags=["alerts"])

ReaderUser = Annotated[User, Depends(require_roles(Role.ADMIN, Role.VIEWER))]


@router.get("", response_model=Page[AlertOut], summary="Alerts, exceptions first")
async def list_alerts(
    user: ReaderUser,
    db: SessionDep,
    page: Annotated[PageParams, Depends()],
    status: AlertStatus | None = None,
    open_only: Annotated[bool, Query(description="Only OPEN/ACKNOWLEDGED when no status")] = True,
    type: AlertType | None = None,
    severity: AlertSeverity | None = None,
    asset_id: uuid.UUID | None = None,
    assignee_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Page[AlertOut]:
    filters = service.AlertFilters(
        status=status, open_only=open_only, type_=type, severity=severity, asset_id=asset_id,
        assignee_id=assignee_id, q=q,
    )  # fmt: skip
    return await service.list_alerts(db, page, filters)


@router.get("/summary", response_model=AlertSummary, summary="Open alert counts (sidebar badge)")
async def summary(user: ReaderUser, db: SessionDep) -> AlertSummary:
    return await service.summary(db)


@router.get("/{alert_id}", response_model=AlertDetail, summary="Alert with its evidence")
async def get_alert(
    alert_id: uuid.UUID, user: ReaderUser, db: SessionDep, storage: StorageDep
) -> AlertDetail:
    return await service.get_alert(db, storage, alert_id, user)


@router.post("/{alert_id}/acknowledge", response_model=AlertDetail, summary="Acknowledge")
async def acknowledge(
    alert_id: uuid.UUID, request: Request, admin: AdminUser, db: SessionDep, storage: StorageDep
) -> AlertDetail:
    return await service.acknowledge(db, storage, alert_id, admin, client_ip(request))


@router.post("/{alert_id}/assign", response_model=AlertDetail, summary="Assign to an admin")
async def assign(
    alert_id: uuid.UUID,
    body: AssignRequest,
    request: Request,
    admin: AdminUser,
    db: SessionDep,
    storage: StorageDep,
) -> AlertDetail:
    return await service.assign(db, storage, alert_id, body, admin, client_ip(request))


@router.post(
    "/{alert_id}/resolve",
    response_model=AlertDetail,
    summary="Resolve with a note; optionally accept the change or approve the relocation",
)
async def resolve(
    alert_id: uuid.UUID,
    body: ResolveRequest,
    request: Request,
    admin: AdminUser,
    db: SessionDep,
    storage: StorageDep,
) -> AlertDetail:
    return await service.close(db, storage, alert_id, body, admin, client_ip(request))


@router.post("/{alert_id}/dismiss", response_model=AlertDetail, summary="Dismiss with a note")
async def dismiss(
    alert_id: uuid.UUID,
    body: DismissRequest,
    request: Request,
    admin: AdminUser,
    db: SessionDep,
    storage: StorageDep,
) -> AlertDetail:
    return await service.close(db, storage, alert_id, body, admin, client_ip(request))
