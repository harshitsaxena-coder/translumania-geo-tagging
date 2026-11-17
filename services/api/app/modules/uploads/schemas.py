"""Image upload request/response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.core.schemas import ApiModel
from app.models.enums import ImageKind

# Camera captures are JPEG; PNG/WebP are accepted for completeness. File extensions are derived
# from the type, never taken from the client.
IMAGE_TYPES: dict[str, str] = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
ImageType = Literal["image/jpeg", "image/png", "image/webp"]


class UploadRequest(ApiModel):
    kind: ImageKind
    content_type: ImageType
    size_bytes: int = Field(gt=0, description="Exact size of the file that will be uploaded")


class UploadSlot(ApiModel):
    key: str
    # Same-origin path (or full URL when storage is addressed directly); PUT the file here with
    # exactly the headers below. Valid until expires_at.
    upload_url: str
    method: Literal["PUT"] = "PUT"
    headers: dict[str, str]
    expires_at: datetime
    # Present this to /uploads/complete after the PUT succeeds.
    ticket: str


class UploadComplete(ApiModel):
    ticket: str = Field(min_length=20, max_length=2000)


class DuplicateMatch(ApiModel):
    image_id: uuid.UUID
    exact: bool  # same bytes (SHA-256)
    distance: int  # perceptual-hash bits that differ (0 = visually identical)


class ImageChecks(ApiModel):
    blur_ok: bool
    brightness_ok: bool
    duplicate: DuplicateMatch | None


class ImageOut(ApiModel):
    id: uuid.UUID
    key: str
    kind: ImageKind
    size_bytes: int
    width: int | None
    height: int | None
    blur_score: float | None
    brightness: float | None
    checks: ImageChecks
    # Plain-language problems for the field app ("retake the photo"); empty when all is well.
    warnings: list[str]
