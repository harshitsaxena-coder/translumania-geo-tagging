"""Fallback console lookup endpoints (E10): engineers and admins only."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request

from app.core.deps import SessionDep, SettingsDep, StorageDep, VisionDep, require_roles
from app.core.request_info import client_ip
from app.models import User
from app.models.enums import Role
from app.modules.consoles import service
from app.modules.consoles.schemas import ConsoleOut, IdentifyOut, IdentifyRequest, NearbyOut

router = APIRouter(prefix="/consoles", tags=["consoles"])

LookupUser = Annotated[User, Depends(require_roles(Role.ENGINEER, Role.ADMIN))]


@router.get(
    "/by-serial/{serial}",
    response_model=ConsoleOut,
    summary="Console with this serial (read from the label barcode on the phone)",
)
async def by_serial(
    request: Request,
    user: LookupUser,
    db: SessionDep,
    serial: Annotated[str, Path(min_length=1, max_length=64)],
) -> ConsoleOut:
    return await service.by_serial(db, serial, user, client_ip(request))


@router.post(
    "/identify",
    response_model=IdentifyOut,
    summary="Read a label photo on the server and return the console with that serial",
)
async def identify(
    body: IdentifyRequest,
    request: Request,
    user: LookupUser,
    db: SessionDep,
    storage: StorageDep,
    vision: VisionDep,
    settings: SettingsDep,
) -> IdentifyOut:
    return await service.identify(
        db, storage, vision, settings, body.image_id, user, client_ip(request)
    )


@router.get(
    "/nearby",
    response_model=NearbyOut,
    summary="Consoles within 2 km of the engineer, nearest first (last resort, region-scoped)",
)
async def nearby(
    request: Request,
    user: LookupUser,
    db: SessionDep,
    lat: Annotated[float, Query(ge=-90, le=90)],
    lng: Annotated[float, Query(ge=-180, le=180)],
) -> NearbyOut:
    return await service.nearby(db, lat, lng, user, client_ip(request))


FitterUser = Annotated[User, Depends(require_roles(Role.SALES, Role.ENGINEER))]


@router.get(
    "/untagged",
    response_model=NearbyOut,
    summary="Consoles without a tag within 2 km, nearest first (to fit a new tag in the field)",
)
async def untagged(
    request: Request,
    user: FitterUser,
    db: SessionDep,
    lat: Annotated[float, Query(ge=-90, le=90)],
    lng: Annotated[float, Query(ge=-180, le=180)],
) -> NearbyOut:
    return await service.nearby(db, lat, lng, user, client_ip(request), untagged_only=True)
