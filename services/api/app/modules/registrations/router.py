"""Registration endpoints (E8): label prefill and console registration."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from app.core.deps import FieldUser, SessionDep, SettingsDep, StorageDep, VisionDep, require_roles
from app.core.request_info import client_ip, user_agent
from app.models import User
from app.models.enums import Role
from app.modules.registrations import service
from app.modules.registrations.schemas import (
    PrefillOut,
    PrefillRequest,
    RegistrationCreate,
    RegistrationOut,
)

router = APIRouter(prefix="/registrations", tags=["registrations"])

SalesUser = Annotated[User, Depends(require_roles(Role.SALES))]


@router.post(
    "/prefill",
    response_model=PrefillOut,
    summary="Read serial (barcode, cross-checked by OCR), REF and mfg date from a label photo",
)
async def prefill(
    body: PrefillRequest,
    request: Request,
    user: FieldUser,
    db: SessionDep,
    storage: StorageDep,
    vision: VisionDep,
    settings: SettingsDep,
) -> PrefillOut:
    return await service.prefill(
        db, storage, vision, settings, body.image_id, user, client_ip(request)
    )


@router.post(
    "",
    response_model=RegistrationOut,
    status_code=status.HTTP_201_CREATED,
    summary="Register a console on an unassigned tag (idempotent per submission_id)",
)
async def register(
    body: RegistrationCreate,
    request: Request,
    user: SalesUser,
    db: SessionDep,
    settings: SettingsDep,
) -> RegistrationOut:
    return await service.register(db, body, user, client_ip(request), user_agent(request), settings)
