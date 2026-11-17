"""Alerts (E11-7, E11-8): list, detail with evidence, and the actions an administrator takes."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field, field_validator

from app.core.schemas import ApiModel
from app.models.enums import (
    AlertSeverity,
    AlertStatus,
    AlertType,
    AssetStatus,
    Condition,
    EntryMethod,
    ImageKind,
    VisitType,
)
from app.modules.tags.schemas import HospitalRef
from app.modules.visits.schemas import RuleResultOut

AlertAction = Literal[
    "acknowledge", "assign", "accept_change", "approve_relocation", "resolve", "dismiss"
]


class UserRef(ApiModel):
    id: uuid.UUID
    full_name: str


class AlertAsset(ApiModel):
    id: uuid.UUID
    serial_number: str
    status: AssetStatus
    hospital: HospitalRef | None


class AlertOut(ApiModel):
    id: uuid.UUID
    type: AlertType
    severity: AlertSeverity
    status: AlertStatus
    title: str
    message: str
    created_at: datetime
    updated_at: datetime
    asset: AlertAsset | None
    subject_user: UserRef | None  # the engineer, for per-engineer alerts
    assignee: UserRef | None
    occurrences: int  # how many times this problem was seen while the alert was open


class EvidencePhoto(ApiModel):
    kind: ImageKind
    url: str  # short-lived, same-origin


class VisitEvidence(ApiModel):
    id: uuid.UUID
    type: VisitType
    created_at: datetime
    entry_method: EntryMethod
    manual_reason: str | None
    engineer: UserRef | None
    lat: float | None
    lng: float | None
    gps_accuracy_m: float | None
    distance_m: float | None
    floor: str | None
    room: str | None
    exact_location: str | None
    condition: Condition | None
    observations: str | None
    results: list[RuleResultOut]
    photos: list[EvidencePhoto]


class AssetRecord(ApiModel):
    """What the console's master record says now (to compare with the visit)."""

    floor: str | None
    room: str | None
    exact_location: str | None
    baseline_lat: float | None
    baseline_lng: float | None
    geofence_radius_m: float | None
    effective_radius_m: float  # the radius the geo-fence rule uses (own or default)


class AlertDetail(AlertOut):
    details: dict[str, Any]
    resolution_note: str | None
    resolved_at: datetime | None
    resolved_by: UserRef | None
    visit: VisitEvidence | None
    record: AssetRecord | None
    actions: list[AlertAction]  # what the current user can do now


class AlertSummary(ApiModel):
    open: int  # OPEN + ACKNOWLEDGED
    exceptions: int  # of which EXCEPTION severity


class AssignRequest(ApiModel):
    assignee_id: uuid.UUID | None  # an active administrator; null = unassign


class _Note(ApiModel):
    note: str = Field(min_length=3, max_length=1000)

    @field_validator("note")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Write a short note (at least 3 characters)")
        return value


class ResolveRequest(_Note):
    # accept_change: the visited floor/room become the record (DATA_MISMATCH from a floor/room
    # change); approve_relocation: the engineer's position becomes the recorded position
    # (LOCATION_MISMATCH, the console was legitimately moved).
    action: Literal["none", "accept_change", "approve_relocation"] = "none"


class DismissRequest(_Note):
    pass
