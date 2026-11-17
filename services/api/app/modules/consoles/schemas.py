"""Fallback console lookup (E10): by label serial, by label photo, or nearby."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import Field

from app.core.schemas import ApiModel
from app.modules.tags.schemas import AssetSummary


class ConsoleOut(AssetSummary):
    """Minimal console details (same as a tag tap shows) plus the distance for the nearby list."""

    distance_m: float | None = None


class IdentifyRequest(ApiModel):
    image_id: uuid.UUID  # the engineer's own pending LABEL_PHOTO


class IdentifyOut(ApiModel):
    # Serial read by the server from the label photo (barcode first, OCR as fallback).
    serial: str | None
    serial_source: Literal["barcode", "ocr"] | None
    console: ConsoleOut | None


class NearbyOut(ApiModel):
    items: list[ConsoleOut]
    radius_m: int = Field(description="Search radius used")
