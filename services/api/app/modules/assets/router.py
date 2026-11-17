"""Console endpoints for the admin dashboard (E12-2): admins and viewers read, admins change."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.core.deps import AdminUser, SessionDep, StorageDep, require_roles
from app.core.request_info import client_ip
from app.core.schemas import Page, PageParams
from app.models import User
from app.models.enums import AssetStatus, Role
from app.modules.assets import service
from app.modules.assets.schemas import (
    AssetDetail,
    AssetRow,
    AssetUpdate,
    AuditEntry,
    MapPoints,
    RetireRequest,
)
from app.modules.visits.queries import VisitRow

router = APIRouter(prefix="/assets", tags=["assets"])

ReaderUser = Annotated[User, Depends(require_roles(Role.ADMIN, Role.VIEWER))]


@router.get("", response_model=Page[AssetRow], summary="Consoles (search, filters, sort)")
async def list_assets(
    user: ReaderUser,
    db: SessionDep,
    page: Annotated[PageParams, Depends()],
    q: Annotated[str | None, Query(max_length=100)] = None,
    status: AssetStatus | None = None,
    hospital_id: uuid.UUID | None = None,
    region: Annotated[str | None, Query(max_length=60)] = None,
    overdue: bool | None = None,
    tagged: Annotated[
        bool | None, Query(description="false: consoles waiting for a tag to be fitted")
    ] = None,
    sort: Annotated[
        str | None,
        Query(
            max_length=40,
            description="serial, status, hospital, last_verified, last_visit, registered, "
            "alerts; prefix - for descending",
        ),
    ] = None,
) -> Page[AssetRow]:
    filters = service.AssetFilters(
        q=q,
        status=status,
        hospital_id=hospital_id,
        region=region,
        overdue=overdue,
        tagged=tagged,
    )
    return await service.list_assets(db, page, filters, sort)


@router.get(
    "/map",
    response_model=MapPoints,
    summary="Console positions for the map (same filters as the list)",
)
async def map_points(
    user: ReaderUser,
    db: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status: AssetStatus | None = None,
    hospital_id: uuid.UUID | None = None,
    region: Annotated[str | None, Query(max_length=60)] = None,
    overdue: bool | None = None,
    tagged: Annotated[
        bool | None, Query(description="false: consoles waiting for a tag to be fitted")
    ] = None,
) -> MapPoints:
    filters = service.AssetFilters(
        q=q,
        status=status,
        hospital_id=hospital_id,
        region=region,
        overdue=overdue,
        tagged=tagged,
    )
    return await service.map_points(db, filters)


# Declared after /map so "map" is never parsed as a console id.
@router.get("/{asset_id}", response_model=AssetDetail, summary="Console detail")
async def get_asset(asset_id: uuid.UUID, user: ReaderUser, db: SessionDep) -> AssetDetail:
    return await service.get_asset(db, asset_id)


@router.get("/{asset_id}/visits", response_model=Page[VisitRow], summary="Console history")
async def asset_visits(
    asset_id: uuid.UUID,
    user: ReaderUser,
    db: SessionDep,
    storage: StorageDep,
    page: Annotated[PageParams, Depends()],
) -> Page[VisitRow]:
    return await service.asset_visits(db, storage, asset_id, page)


@router.get("/{asset_id}/audit", response_model=Page[AuditEntry], summary="Console audit trail")
async def asset_audit(
    asset_id: uuid.UUID, user: ReaderUser, db: SessionDep, page: Annotated[PageParams, Depends()]
) -> Page[AuditEntry]:
    return await service.asset_audit(db, asset_id, page)


@router.patch("/{asset_id}", response_model=AssetDetail, summary="Correct the console's record")
async def update_asset(
    asset_id: uuid.UUID, body: AssetUpdate, request: Request, admin: AdminUser, db: SessionDep
) -> AssetDetail:
    return await service.update_asset(db, asset_id, body, admin, client_ip(request))


@router.post("/{asset_id}/retire", response_model=AssetDetail, summary="Retire the console")
async def retire_asset(
    asset_id: uuid.UUID, body: RetireRequest, request: Request, admin: AdminUser, db: SessionDep
) -> AssetDetail:
    return await service.retire_asset(db, asset_id, body, admin, client_ip(request))
