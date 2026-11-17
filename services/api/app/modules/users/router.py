from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from app.core.deps import AdminUser, SessionDep
from app.core.request_info import client_ip
from app.core.schemas import Page, PageParams
from app.models.enums import Role
from app.modules.users import service
from app.modules.users.schemas import PasswordReset, UserCreate, UserOut, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=Page[UserOut])
async def list_users(
    admin: AdminUser,
    db: SessionDep,
    page: Annotated[PageParams, Depends()],
    q: Annotated[str | None, Query(max_length=100)] = None,
    role: Role | None = None,
    active: bool | None = None,
) -> Page[UserOut]:
    return await service.list_users(db, page, q, role, active)


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: UserCreate, request: Request, admin: AdminUser, db: SessionDep
) -> UserOut:
    user = await service.create_user(db, body, admin, client_ip(request))
    return UserOut.model_validate(user)


@router.get("/{user_id}", response_model=UserOut)
async def get_user(user_id: uuid.UUID, admin: AdminUser, db: SessionDep) -> UserOut:
    return UserOut.model_validate(await service.get_user(db, user_id))


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID, body: UserUpdate, request: Request, admin: AdminUser, db: SessionDep
) -> UserOut:
    user = await service.update_user(db, user_id, body, admin, client_ip(request))
    return UserOut.model_validate(user)


@router.post("/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(
    user_id: uuid.UUID, body: PasswordReset, request: Request, admin: AdminUser, db: SessionDep
) -> None:
    await service.reset_password(db, user_id, body.new_password, admin, client_ip(request))
