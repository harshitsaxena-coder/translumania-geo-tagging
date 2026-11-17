"""Image uploads: phones PUT photos straight to object storage with pre-signed URLs."""

from __future__ import annotations

from fastapi import APIRouter, Request, status

from app.core.deps import FieldUser, SessionDep, SettingsDep, StorageDep, VisionDep
from app.core.request_info import client_ip
from app.modules.uploads import service
from app.modules.uploads.schemas import ImageOut, UploadComplete, UploadRequest, UploadSlot

router = APIRouter(prefix="/uploads", tags=["uploads"])


@router.post(
    "",
    response_model=UploadSlot,
    status_code=status.HTTP_201_CREATED,
    summary="Get a short-lived pre-signed URL to upload one photo",
)
async def create_upload(
    body: UploadRequest, user: FieldUser, storage: StorageDep, settings: SettingsDep
) -> UploadSlot:
    return service.issue_slot(storage, settings, body, user)


@router.post(
    "/complete",
    response_model=ImageOut,
    summary="Finish an upload: verify the file, run quality and duplicate checks, store the image",
)
async def complete_upload(
    body: UploadComplete,
    request: Request,
    user: FieldUser,
    db: SessionDep,
    storage: StorageDep,
    vision: VisionDep,
    settings: SettingsDep,
) -> ImageOut:
    return await service.complete(
        db, storage, vision, settings, body.ticket, user, client_ip(request)
    )
