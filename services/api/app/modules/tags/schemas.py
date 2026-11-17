"""NFC tag request/response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from app.core.schemas import ApiModel
from app.models.enums import AssetStatus, Condition, TagStatus

MAX_BATCH = 500


class TagBatchCreate(ApiModel):
    count: int = Field(ge=1, le=MAX_BATCH, description="Number of new tags (1-500)")


class CreatedTag(ApiModel):
    id: uuid.UUID
    code: str
    # Contains the secret token. Returned only once, at creation; never stored or logged.
    url: str


class TagResolveRequest(ApiModel):
    # In the body, never the path: paths are written to access logs. Validation errors never
    # echo the input back (see core/errors.py).
    token: str = Field(min_length=16, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


# The tag's printed code, as typed: "TG-0012", "tg 12" or "12" (normalised by the service).
TagCode = Annotated[str, Field(min_length=1, max_length=16, pattern=r"^[A-Za-z0-9 -]+$")]


class TagLookupRequest(ApiModel):
    code: TagCode


class TagFit(ApiModel):
    """A field user fits a new (working) tag to a console registered without one (E10-6)."""

    token: str = Field(min_length=16, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    asset_id: uuid.UUID


NextAction = Literal["register", "verify", "none"]
ResolveOutcome = Literal[
    "ready_to_register",  # SALES + unassigned tag
    "ready_to_verify",  # ENGINEER + active tag
    "already_registered",  # SALES + active tag
    "not_registered",  # ENGINEER + unassigned tag
    "asset_retired",  # active tag on a retired console
    "tag_revoked",  # any role
    "view_only",  # ADMIN / VIEWER: information only, actions happen in the dashboard
]


class TagRef(ApiModel):
    id: uuid.UUID
    code: str
    status: TagStatus


class HospitalRef(ApiModel):
    id: uuid.UUID
    name: str
    city: str


class AssetSummary(ApiModel):
    """Minimal console details for the field app (no personal data)."""

    id: uuid.UUID
    serial_number: str
    ref_number: str | None
    model: str | None
    status: AssetStatus
    hospital: HospitalRef | None
    floor: str | None
    room: str | None
    exact_location: str | None
    condition: Condition | None
    last_verified_at: datetime | None


class TagResolveOut(ApiModel):
    tag: TagRef
    asset: AssetSummary | None
    next_action: NextAction
    outcome: ResolveOutcome
    message: str


class TagBatchOut(ApiModel):
    count: int
    first_code: str
    last_code: str
    # True outside production: these URLs point at a test/staging domain. Label the physical
    # tags TEST and never install them on consoles.
    test_tags: bool
    tag_base_url: str
    tags: list[CreatedTag]


# ---------------------------------------------------------------- lifecycle (E4-3)

Reason = Annotated[str, Field(min_length=3, max_length=300)]


class AssetBrief(ApiModel):
    id: uuid.UUID
    serial_number: str
    status: AssetStatus
    hospital: HospitalRef | None


class TagOut(ApiModel):
    id: uuid.UUID
    code: str
    status: TagStatus
    asset: AssetBrief | None
    assigned_at: datetime | None
    revoked_at: datetime | None
    revoke_reason: str | None
    replaced_by_id: uuid.UUID | None
    created_at: datetime


class TagAssign(ApiModel):
    asset_id: uuid.UUID


class TagRevoke(ApiModel):
    reason: Reason


class TagReplace(ApiModel):
    new_tag_id: uuid.UUID
    reason: Reason
