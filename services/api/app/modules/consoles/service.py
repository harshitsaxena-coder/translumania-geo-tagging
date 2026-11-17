"""Fallback console lookup when the NFC tag can't be used (E10-1, E10-2).

Engineers identify a console by its label (the server reads the label photo, so the serial is
proven, not typed) or, as a last resort, pick it from the consoles near them. Every lookup is
audited and returns the same minimal fields as a tag tap; the gateway rate-limits these
endpoints so they can't be used to list the registry.
"""

from __future__ import annotations

import math
import re
import uuid

from sqlalchemy import Float, and_, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.core.rules import allowed_ref_numbers
from app.core.storage import Storage
from app.core.vision import VisionClient
from app.models import Asset, Hospital, NfcTag, User
from app.models.enums import AssetStatus, ImageKind, TagStatus
from app.modules.audit import service as audit
from app.modules.consoles.schemas import ConsoleOut, IdentifyOut, NearbyOut
from app.modules.registrations.service import read_label
from app.modules.uploads.service import own_pending_image

logger = get_logger("consoles")

EARTH_RADIUS_M = 6_371_000.0
NEARBY_RADIUS_M = 2_000
NEARBY_LIMIT = 20
_SERIAL = re.compile(r"^[A-Za-z0-9 -]{3,64}$")  # spaces and dashes are ignored when matching


def _not_found(serial: str) -> NotFoundError:
    return NotFoundError(
        f"No console with serial {serial} is registered. Choose it from the nearby list instead.",
        code="console_not_found",
    )


async def _by_serial(db: AsyncSession, serial: str) -> Asset | None:
    norm = re.sub(r"[\s-]", "", serial).upper()
    column = func.upper(func.replace(func.replace(Asset.serial_number, "-", ""), " ", ""))
    return (
        await db.execute(
            select(Asset)
            .options(selectinload(Asset.hospital))
            .where(column == norm, Asset.status != AssetStatus.RETIRED)
        )
    ).scalar_one_or_none()


def _lookup_audit(
    db: AsyncSession, user: User, ip: str | None, method: str, asset: Asset | None, **extra: object
) -> None:
    audit.record(
        db, action="console.lookup", entity_type="asset", entity_id=asset.id if asset else None,
        actor_id=user.id, ip=ip, after={"method": method, "found": asset is not None, **extra},
    )  # fmt: skip


async def by_serial(db: AsyncSession, serial: str, user: User, ip: str | None) -> ConsoleOut:
    """Console with this serial (the phone read it from the label's barcode)."""
    if not _SERIAL.match(serial):
        raise _not_found(serial[:64])
    asset = await _by_serial(db, serial)
    _lookup_audit(db, user, ip, "serial", asset)
    await db.commit()
    logger.info("console lookup", extra={"method": "serial", "found": asset is not None,
                                         "user_id": str(user.id)})  # fmt: skip
    if asset is None:
        raise _not_found(serial)
    return ConsoleOut.model_validate(asset)


async def identify(
    db: AsyncSession,
    storage: Storage,
    vision: VisionClient,
    settings: Settings,
    image_id: uuid.UUID,
    user: User,
    ip: str | None,
) -> IdentifyOut:
    """Read the label photo on the server and find the console with that serial."""
    image = await own_pending_image(db, image_id, user, ImageKind.LABEL_PHOTO, lock=True)
    reading = await read_label(
        db, storage, vision, settings, image, user, ip, await allowed_ref_numbers(db)
    )
    serial_info = reading.get("serial") or {}
    serial = serial_info.get("value")
    source = serial_info.get("source") if serial else None
    asset = await _by_serial(db, serial) if serial else None
    _lookup_audit(db, user, ip, "label_photo", asset, serial_read=serial is not None)
    await db.commit()
    logger.info("console lookup", extra={"method": "label_photo", "serial_read": bool(serial),
                                         "found": asset is not None,
                                         "user_id": str(user.id)})  # fmt: skip
    return IdentifyOut(
        serial=serial,
        serial_source=source if source in ("barcode", "ocr") else None,
        console=ConsoleOut.model_validate(asset) if asset else None,
    )


def _distance(lat: float, lng: float) -> ColumnElement[float]:
    """Haversine distance in metres from (lat, lng) to the console's recorded position, in SQL."""
    dlat = func.radians(Asset.baseline_lat - lat) / 2
    dlng = func.radians(Asset.baseline_lng - lng) / 2
    a = func.power(func.sin(dlat), 2) + func.cos(func.radians(lat)) * func.cos(
        func.radians(Asset.baseline_lat)
    ) * func.power(func.sin(dlng), 2)
    return cast(2 * EARTH_RADIUS_M * func.asin(func.sqrt(a)), Float)


async def nearby(
    db: AsyncSession,
    lat: float,
    lng: float,
    user: User,
    ip: str | None,
    *,
    untagged_only: bool = False,
) -> NearbyOut:
    """Consoles recorded within 2 km of the user, nearest first, in their region.

    ``untagged_only``: consoles without an active tag (registered without one, E10-6), for
    fitting a new tag in the field."""
    radius = NEARBY_RADIUS_M
    # Bounding box first (cheap), exact distance second.
    dlat = math.degrees(radius / EARTH_RADIUS_M)
    dlng = math.degrees(radius / (EARTH_RADIUS_M * max(math.cos(math.radians(lat)), 0.01)))
    dist = _distance(lat, lng).label("distance_m")
    conditions = [
        Asset.status != AssetStatus.RETIRED,
        Asset.baseline_lat.between(lat - dlat, lat + dlat),
        Asset.baseline_lng.between(lng - dlng, lng + dlng),
    ]
    if untagged_only:
        has_tag = select(NfcTag.id).where(
            NfcTag.asset_id == Asset.id, NfcTag.status == TagStatus.ACTIVE
        )
        conditions.append(~has_tag.exists())
    if user.region:  # engineers see their own region (hospitals without a region stay visible)
        conditions.append(or_(Hospital.region.is_(None), Hospital.region == user.region))
    rows = (
        await db.execute(
            select(Asset, dist)
            .outerjoin(Hospital, Hospital.id == Asset.hospital_id)
            .options(selectinload(Asset.hospital))
            .where(and_(*conditions), _distance(lat, lng) <= radius)
            .order_by(dist)
            .limit(NEARBY_LIMIT)
        )
    ).all()
    items = []
    for asset, distance in rows:
        out = ConsoleOut.model_validate(asset)
        out.distance_m = round(float(distance), 1)
        items.append(out)
    audit.record(
        db, action="console.nearby", entity_type="asset", entity_id=None, actor_id=user.id,
        ip=ip, after={"results": len(items), "radius_m": radius, "untagged_only": untagged_only},
    )  # fmt: skip
    await db.commit()
    logger.info("console nearby", extra={"results": len(items), "untagged_only": untagged_only,
                                         "user_id": str(user.id)})  # fmt: skip
    return NearbyOut(items=items, radius_m=radius)
