"""Hospital endpoints: picker search (any signed-in user), create (field + admin), admin update."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from app.core.deps import AdminUser, CurrentUser, GeocoderDep, SessionDep, require_roles
from app.core.errors import AppError
from app.core.geocode import GeocoderUnavailableError
from app.core.logging import get_logger
from app.core.request_info import client_ip
from app.core.schemas import Page, PageParams
from app.models import User
from app.models.enums import HospitalStatus, Role
from app.modules.hospitals import importer, service
from app.modules.hospitals.schemas import (
    GeocodeOut,
    GeocodeRequest,
    HospitalCreate,
    HospitalOut,
    HospitalUpdate,
)

router = APIRouter(prefix="/hospitals", tags=["hospitals"])
logger = get_logger("hospitals")

CreatorUser = Annotated[User, Depends(require_roles(Role.SALES, Role.ENGINEER, Role.ADMIN))]


@router.get(
    "",
    response_model=Page[HospitalOut],
    summary="Search hospitals (nearest first when lat/lng are given)",
)
async def search_hospitals(
    user: CurrentUser,
    db: SessionDep,
    page: Annotated[PageParams, Depends()],
    q: Annotated[str | None, Query(max_length=100)] = None,
    lat: Annotated[float | None, Query(ge=-90, le=90)] = None,
    lng: Annotated[float | None, Query(ge=-180, le=180)] = None,
    status: HospitalStatus | None = None,
) -> Page[HospitalOut]:
    return await service.search(db, user, page, q, lat, lng, status)


@router.post(
    "",
    response_model=HospitalOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a hospital (field staff: pending admin review)",
)
async def create_hospital(
    body: HospitalCreate, request: Request, user: CreatorUser, db: SessionDep
) -> HospitalOut:
    return await service.create(db, body, user, client_ip(request))


@router.post(
    "/import/check",
    response_model=importer.CheckResult,
    summary="Check a hospital CSV: what each row will do (new / update / unchanged / error)",
)
async def check_import(
    body: importer.CheckRequest, admin: AdminUser, db: SessionDep
) -> importer.CheckResult:
    return await importer.check(db, body.csv)


@router.post(
    "/import",
    response_model=importer.ApplyResult,
    summary="Save reviewed hospital rows in one transaction (creates and updates; never deletes)",
)
async def apply_import(
    body: importer.ApplyRequest, request: Request, admin: AdminUser, db: SessionDep
) -> importer.ApplyResult:
    return await importer.apply(db, body.rows, admin, client_ip(request))


@router.patch("/{hospital_id}", response_model=HospitalOut, summary="Edit or approve a hospital")
async def update_hospital(
    hospital_id: uuid.UUID, body: HospitalUpdate, request: Request, admin: AdminUser, db: SessionDep
) -> HospitalOut:
    return await service.update(db, hospital_id, body, admin, client_ip(request))


@router.post(
    "/geocode",
    response_model=GeocodeOut,
    summary="Locate a hospital address with OpenStreetMap (cached; admin, for the hospital import)",
)
async def geocode(
    body: GeocodeRequest, admin: AdminUser, db: SessionDep, geocoder: GeocoderDep
) -> GeocodeOut:
    try:
        result = await geocoder.lookup(db, body.query)
    except GeocoderUnavailableError as exc:
        logger.warning("geocoder unavailable", extra={"reason": str(exc)})
        raise AppError(
            "Address lookup is unavailable right now. Try again later or enter the position by hand.",
            code="geocoder_unavailable",
            status_code=503,
        ) from None
    await db.commit()  # keep the cache entry
    return GeocodeOut(
        found=result.found,
        lat=result.lat,
        lng=result.lng,
        display_name=result.display_name,
        cached=result.cached,
    )
