"""Verification visit endpoint (E9)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from app.core.deps import SessionDep, SettingsDep, StorageDep, VisionDep, require_roles
from app.core.request_info import client_ip, user_agent
from app.core.schemas import Page, PageParams
from app.models import User
from app.models.enums import EntryMethod, Role, VisitStatus, VisitType
from app.modules.visits import queries, service
from app.modules.visits.schemas import VisitCreate, VisitOut

router = APIRouter(prefix="/visits", tags=["visits"])

EngineerUser = Annotated[User, Depends(require_roles(Role.ENGINEER))]
ReaderUser = Annotated[User, Depends(require_roles(Role.ADMIN, Role.VIEWER))]


@router.post(
    "",
    response_model=VisitOut,
    status_code=status.HTTP_201_CREATED,
    summary="Record a verification visit; returns the outcome with plain-language reasons",
)
async def create_visit(
    body: VisitCreate,
    request: Request,
    user: EngineerUser,
    db: SessionDep,
    storage: StorageDep,
    vision: VisionDep,
    settings: SettingsDep,
) -> VisitOut:
    return await service.create_visit(
        db, body, user, client_ip(request), user_agent(request),
        storage=storage, vision=vision, settings=settings,
    )  # fmt: skip


@router.get("", response_model=Page[queries.VisitRow], summary="Visits for the dashboard (E12-3)")
async def list_visits(
    user: ReaderUser,
    db: SessionDep,
    page: Annotated[PageParams, Depends()],
    status: VisitStatus | None = None,
    type: VisitType | None = None,
    entry_method: EntryMethod | None = None,
    user_id: uuid.UUID | None = None,
    asset_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    sort: Annotated[
        str | None, Query(max_length=40, description="created, status, distance; - = descending")
    ] = None,
) -> Page[queries.VisitRow]:
    filters = queries.VisitFilters(
        status=status, type_=type, entry_method=entry_method, user_id=user_id, asset_id=asset_id,
        date_from=date_from, date_to=date_to,
    )  # fmt: skip
    return await queries.list_visits(db, page, filters, sort)
