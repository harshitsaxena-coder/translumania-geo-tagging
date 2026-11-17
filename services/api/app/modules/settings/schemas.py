"""Settings sections an admin can edit (E12-11). Ranges keep every value sensible.

Each section maps to one ``app_settings`` key. A section is always sent whole; fields the screen
doesn't show (e.g. ``duplicate_phash_distance``) are kept as they are in the database.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import Field, field_validator, model_validator

from app.core.schemas import ApiModel
from app.models.enums import AlertSeverity
from app.modules.alerts.schemas import UserRef


class Geofence(ApiModel):
    default_radius_m: Annotated[int, Field(ge=10, le=5_000)]


class Location(ApiModel):
    weak_accuracy_m: Annotated[float, Field(ge=5, le=500)]


class Photos(ApiModel):
    min_blur_score: Annotated[float, Field(ge=0, le=1_000)]
    min_brightness: Annotated[float, Field(ge=0, le=254)]
    max_brightness: Annotated[float, Field(ge=1, le=255)]
    max_photo_age_min: Annotated[float, Field(ge=1, le=1_440)]

    @model_validator(mode="after")
    def _brightness_range(self) -> Self:
        if self.min_brightness >= self.max_brightness:
            raise ValueError("'Too dark below' must be lower than 'Too bright above'")
        return self


class Anomalies(ApiModel):
    window_days: Annotated[int, Field(ge=1, le=90)]
    max_manual_entries: Annotated[int, Field(ge=1, le=100)]
    max_exceptions: Annotated[int, Field(ge=1, le=100)]


class Verification(ApiModel):
    overdue_after_days: Annotated[int, Field(ge=1, le=730)]


_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ./-]{0,31}$")


class ConsoleModels(ApiModel):
    allowed_ref_numbers: Annotated[list[Annotated[str, Field(max_length=40)]], Field(max_length=50)]

    @field_validator("allowed_ref_numbers")
    @classmethod
    def _clean(cls, values: list[str]) -> list[str]:
        out: list[str] = []
        for raw in values:
            value = raw.strip()
            if not _REF.match(value):
                raise ValueError(f"'{value[:40]}' is not a model number (letters, digits, - . /)")
            if value.lower() not in {v.lower() for v in out}:
                out.append(value)
        return out


class Notifications(ApiModel):
    email_enabled: bool
    sms_enabled: bool
    email_min_severity: AlertSeverity
    sms_min_severity: AlertSeverity


class Retention(ApiModel):
    """How long personal data no longer needed is kept (E14-6)."""

    notifications_days: Annotated[int, Field(ge=7, le=3_650)]
    sessions_days: Annotated[int, Field(ge=1, le=365)]


_KEY = r"^[a-z][a-z0-9_]{1,39}$"


class ExtraField(ApiModel):
    """One admin-defined question on the field forms (E12-15)."""

    key: Annotated[str, Field(pattern=_KEY)]  # stable id of the answers; never reused
    label: Annotated[str, Field(min_length=2, max_length=80)]
    type: Literal["text", "number", "yes_no", "choice"]
    where: Literal["registration", "verification", "both"]
    required: bool = False
    active: bool = True  # off = hidden on the forms; past answers are kept
    options: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=60)]],
        Field(default_factory=list, max_length=20),
    ]
    min: float | None = None
    max: float | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.type == "choice":
            if not 2 <= len(self.options) <= 20 or len(set(self.options)) != len(self.options):
                raise ValueError(f"'{self.label}': a choice needs 2-20 different options")
        elif self.options:
            raise ValueError(f"'{self.label}': only choice questions have options")
        if self.type != "number" and (self.min is not None or self.max is not None):
            raise ValueError(f"'{self.label}': only number questions have a range")
        if self.min is not None and self.max is not None and self.min >= self.max:
            raise ValueError(f"'{self.label}': the lowest value must be below the highest")
        return self


class ExtraFields(ApiModel):
    fields: Annotated[list[ExtraField], Field(max_length=15)]

    @model_validator(mode="after")
    def _unique_keys(self) -> Self:
        keys = [f.key for f in self.fields]
        if len(set(keys)) != len(keys):
            raise ValueError("Each question needs its own key")
        return self


class SectionChange(ApiModel):
    section: str
    updated_at: datetime
    updated_by: UserRef | None


class SettingsOut(ApiModel):
    geofence: Geofence
    location: Location
    photos: Photos
    anomalies: Anomalies
    verification: Verification
    console_models: ConsoleModels
    notifications: Notifications
    retention: Retention
    extra_fields: ExtraFields
    changes: list[SectionChange]  # last change per section (sections never edited are absent)


class SettingsUpdate(ApiModel):
    """Only the sections given are changed."""

    geofence: Geofence | None = None
    location: Location | None = None
    photos: Photos | None = None
    anomalies: Anomalies | None = None
    verification: Verification | None = None
    console_models: ConsoleModels | None = None
    notifications: Notifications | None = None
    retention: Retention | None = None
    extra_fields: ExtraFields | None = None
