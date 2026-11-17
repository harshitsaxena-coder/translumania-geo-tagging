"""NFC tag endpoints. Tokens never appear in paths (paths are logged); see service.py."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from app.core.deps import AdminUser, CurrentUser, SessionDep, SettingsDep, require_roles
from app.core.request_info import client_ip
from app.core.schemas import Page, PageParams
from app.models import User
from app.models.enums import Role, TagStatus
from app.modules.tags import service
from app.modules.tags.schemas import (
    TagAssign,
    TagBatchCreate,
    TagBatchOut,
    TagFit,
    TagLookupRequest,
    TagOut,
    TagReplace,
    TagResolveOut,
    TagResolveRequest,
    TagRevoke,
)

router = APIRouter(prefix="/tags", tags=["tags"])


@router.post(
    "/batches",
    response_model=TagBatchOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a batch of unassigned tags (URLs are returned only in this response)",
)
async def create_batch(
    body: TagBatchCreate,
    request: Request,
    admin: AdminUser,
    db: SessionDep,
    settings: SettingsDep,
) -> TagBatchOut:
    return await service.create_batch(db, settings, body.count, admin.id, client_ip(request))


@router.post(
    "/resolve",
    response_model=TagResolveOut,
    summary="What the signed-in user can do with a tapped tag (token in the body, never the path)",
)
async def resolve(
    body: TagResolveRequest, request: Request, user: CurrentUser, db: SessionDep
) -> TagResolveOut:
    return await service.resolve(db, body.token, user, client_ip(request))


@router.post(
    "/lookup",
    response_model=TagResolveOut,
    summary="Like /resolve, but by the tag's printed TG code (when the phone can't read the tag)",
)
async def lookup(
    body: TagLookupRequest, request: Request, user: CurrentUser, db: SessionDep
) -> TagResolveOut:
    return await service.lookup(db, body.code, user, client_ip(request))


FieldStaff = Annotated[User, Depends(require_roles(Role.SALES, Role.ENGINEER))]


@router.post(
    "/fit",
    response_model=TagOut,
    summary="Fit a tapped, unassigned tag to a console that has no tag (field staff)",
)
async def fit(body: TagFit, request: Request, user: FieldStaff, db: SessionDep) -> TagOut:
    return await service.fit(db, body.token, body.asset_id, user, client_ip(request))


# ---------------------------------------------------------------- lifecycle (E4-3)

ReaderUser = Annotated[User, Depends(require_roles(Role.ADMIN, Role.VIEWER))]


@router.get(
    "", response_model=Page[TagOut], summary="List tags (filter by status, search code/serial)"
)
async def list_tags(
    reader: ReaderUser,
    db: SessionDep,
    page: Annotated[PageParams, Depends()],
    status: TagStatus | None = None,
    q: Annotated[str | None, Query(max_length=64)] = None,
) -> Page[TagOut]:
    return await service.list_tags(db, page, status, q)


@router.get("/{tag_id}", response_model=TagOut)
async def get_tag(tag_id: uuid.UUID, reader: ReaderUser, db: SessionDep) -> TagOut:
    return TagOut.model_validate(await service.get_tag(db, tag_id))


@router.post(
    "/{tag_id}/assign", response_model=TagOut, summary="Bind an unassigned tag to a console"
)
async def assign(
    tag_id: uuid.UUID, body: TagAssign, request: Request, admin: AdminUser, db: SessionDep
) -> TagOut:
    return await service.assign(db, tag_id, body.asset_id, admin, client_ip(request))


@router.post("/{tag_id}/revoke", response_model=TagOut, summary="Revoke a tag (final)")
async def revoke(
    tag_id: uuid.UUID, body: TagRevoke, request: Request, admin: AdminUser, db: SessionDep
) -> TagOut:
    return await service.revoke(db, tag_id, body.reason, admin, client_ip(request))


@router.post(
    "/{tag_id}/replace",
    response_model=TagOut,
    summary="Move the console from this active tag to an unassigned one (returns the new tag)",
)
async def replace(
    tag_id: uuid.UUID, body: TagReplace, request: Request, admin: AdminUser, db: SessionDep
) -> TagOut:
    return await service.replace(
        db, tag_id, body.new_tag_id, body.reason, admin, client_ip(request)
    )
