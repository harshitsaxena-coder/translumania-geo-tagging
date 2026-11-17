"""Settings endpoints (E12-11): administrators only."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Request

from app.core import extra_fields
from app.core.deps import AdminUser, CurrentUser, SessionDep
from app.core.request_info import client_ip
from app.modules.settings import service
from app.modules.settings.schemas import ExtraField, SettingsOut, SettingsUpdate

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=SettingsOut, summary="Business rules in force")
async def read_settings(admin: AdminUser, db: SessionDep) -> SettingsOut:
    return await service.read(db)


@router.put(
    "",
    response_model=SettingsOut,
    summary="Change one or more sections (applies to the next visit; audited)",
)
async def update_settings(
    body: SettingsUpdate, request: Request, admin: AdminUser, db: SessionDep
) -> SettingsOut:
    return await service.update(db, body, admin, client_ip(request))


@router.get(
    "/extra-fields",
    response_model=list[ExtraField],
    summary="Active extra questions for a field form (E12-15; any signed-in user)",
)
async def form_extra_fields(
    user: CurrentUser,
    db: SessionDep,
    form: Annotated[extra_fields.Form, Query(description="registration or verification")],
) -> list[ExtraField]:
    defs = extra_fields.for_form(await extra_fields.definitions(db), form)
    return [ExtraField.model_validate(f) for f in defs]
