"""Consoles (assets) for the admin dashboard (E12-2): list, detail, history, audit, edit, retire."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import Field, field_validator

from app.core.extra_fields import ExtraAnswer
from app.core.schemas import ApiModel
from app.models.enums import AssetStatus, Condition, TagStatus
from app.modules.visits.queries import HospitalBrief, UserBrief


class TagBrief(ApiModel):
    id: uuid.UUID
    code: str
    status: TagStatus


class AssetRow(ApiModel):
    id: uuid.UUID
    serial_number: str
    ref_number: str | None
    model: str | None
    status: AssetStatus
    hospital: HospitalBrief | None
    floor: str | None
    room: str | None
    last_visit_at: datetime | None
    last_verified_at: datetime | None
    open_alerts: int
    overdue: bool  # no visit within the overdue period (setting verification.overdue_after_days)
    tag_code: str | None  # the console's ACTIVE tag


class AssetDetail(AssetRow):
    mfg_date: date | None
    exact_location: str | None
    condition: Condition | None
    baseline_lat: float | None
    baseline_lng: float | None
    geofence_radius_m: int | None  # the console's own radius (None = default)
    effective_radius_m: float  # radius the geo-fence rule uses
    registered_at: datetime | None
    registered_by: UserBrief | None
    created_at: datetime
    updated_at: datetime
    tags: list[TagBrief]  # every tag this console has had, newest first
    visits_total: int
    extra: list[ExtraAnswer]  # answers to the extra questions at registration (E12-15)


class MapPoint(ApiModel):
    id: uuid.UUID
    serial_number: str
    status: AssetStatus
    lat: float
    lng: float
    overdue: bool
    open_alerts: int
    hospital_name: str | None


class MapPoints(ApiModel):
    items: list[MapPoint]  # consoles with a recorded position, matching the filters
    total: int
    truncated: bool  # more than the map limit matched (narrow the filters)


class AuditEntry(ApiModel):
    id: int
    action: str
    created_at: datetime
    actor: UserBrief | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None


class AssetUpdate(ApiModel):
    """Admin corrections; only the fields sent are changed."""

    hospital_id: uuid.UUID | None = None
    floor: str | None = Field(default=None, max_length=40)
    room: str | None = Field(default=None, max_length=80)
    exact_location: str | None = Field(default=None, max_length=200)
    geofence_radius_m: int | None = Field(default=None, ge=10, le=5000)

    @field_validator("floor", "room", "exact_location")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class RetireRequest(ApiModel):
    reason: str = Field(min_length=3, max_length=300)

    @field_validator("reason")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("Give a short reason (at least 3 characters)")
        return value
