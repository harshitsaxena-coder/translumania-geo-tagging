"""Hospital request/response schemas."""

from __future__ import annotations

import uuid
from typing import Annotated

from pydantic import Field

from app.core.schemas import ApiModel
from app.models.enums import HospitalStatus

Lat = Annotated[float, Field(ge=-90, le=90)]
Lng = Annotated[float, Field(ge=-180, le=180)]


class HospitalOut(ApiModel):
    id: uuid.UUID
    name: str
    city: str
    state: str | None
    pincode: str | None
    address: str | None
    lat: float | None
    lng: float | None
    region: str | None
    status: HospitalStatus
    # Metres from the caller's position when lat/lng were given (and the hospital has coordinates).
    distance_m: float | None = None


class HospitalCreate(ApiModel):
    name: str = Field(min_length=2, max_length=200)
    city: str = Field(min_length=2, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    address: str | None = Field(default=None, max_length=500)
    # Field staff may attach their current position as the hospital's approximate location.
    lat: Lat | None = None
    lng: Lng | None = None


class HospitalUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    city: str | None = Field(default=None, min_length=2, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    pincode: str | None = Field(default=None, pattern=r"^\d{6}$")
    address: str | None = Field(default=None, max_length=500)
    lat: Lat | None = None
    lng: Lng | None = None
    region: str | None = Field(default=None, max_length=60)
    status: HospitalStatus | None = None


class GeocodeRequest(ApiModel):
    """Hospital name and address to locate (E13-2), e.g. "Ruby Hall Clinic, Sassoon Road, Pune"."""

    query: str = Field(min_length=3, max_length=300)


class GeocodeOut(ApiModel):
    found: bool
    lat: float | None
    lng: float | None
    display_name: str | None  # the address OpenStreetMap matched, for the admin to check
    cached: bool
