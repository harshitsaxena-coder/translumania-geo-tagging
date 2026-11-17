"""Dashboard statistics endpoints (E12-1): admins and viewers."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.deps import SessionDep, require_roles
from app.models import User
from app.models.enums import Role
from app.modules.stats import service
from app.modules.stats.schemas import EngineerActivity, OverviewStats

router = APIRouter(prefix="/stats", tags=["stats"])

ReaderUser = Annotated[User, Depends(require_roles(Role.ADMIN, Role.VIEWER))]


@router.get("/overview", response_model=OverviewStats, summary="Overview numbers")
async def overview(user: ReaderUser, db: SessionDep) -> OverviewStats:
    return await service.overview(db)


@router.get("/engineers", response_model=list[EngineerActivity], summary="Activity per engineer")
async def engineers(
    user: ReaderUser, db: SessionDep, days: Annotated[int, Query(ge=1, le=365)] = 30
) -> list[EngineerActivity]:
    return await service.engineers(db, days)
