"""Console registration by sales staff (E8).

Flow: tap an unassigned tag (or type its printed TG code, E10-5; or, with no working tag at all,
register without one, E10-6) → label photo (uploaded, then *prefilled* by the vision service:
serial from the barcode cross-checked by OCR, REF, manufacturing date) → user reviews/corrects
→ hospital, location, condition, console photo, GPS → ``register``.

``register`` is one transaction: the tag (looked up by token hash or code, and locked) must still
be unassigned (unless there is no tag), the serial must be new, both photos must be the user's own pending uploads; it then
creates the asset (PENDING_VERIFICATION, GPS baseline), activates the tag, records the
registration visit with the OCR output, the extracted values and the user's corrections
*computed on the server* from the stored prefill (E8-4), attaches the photos and audits it all.
Resubmitting the same ``submission_id`` returns the first result (safe on weak networks).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import extra_fields
from app.core.config import Settings
from app.core.errors import AppError, ConflictError, NotFoundError, ValidationFailedError
from app.core.logging import get_logger
from app.core.rules import allowed_ref_numbers, verification_rules
from app.core.security import hash_token
from app.core.storage import Storage
from app.core.vision import VisionClient, VisionRejectedError, VisionUnavailableError
from app.models import Asset, Hospital, NfcTag, User, Visit, VisitImage
from app.models.enums import (
    AssetStatus,
    EntryMethod,
    HospitalStatus,
    ImageKind,
    TagStatus,
    VisitStatus,
    VisitType,
)
from app.modules.alerts.generation import raise_for_registration
from app.modules.audit import service as audit
from app.modules.registrations.schemas import (
    HospitalBrief,
    PrefillOut,
    RegisteredAsset,
    RegisteredTag,
    RegistrationCreate,
    RegistrationOut,
    SuggestedDate,
    SuggestedRef,
    SuggestedSerial,
)
from app.modules.tags import service as tags
from app.modules.uploads.service import own_pending_image

logger = get_logger("registrations")


# ---------------------------------------------------------------- prefill (E8-2)


def _prefill_out(image: VisitImage, options: list[str]) -> PrefillOut:
    label: dict[str, Any] = image.checks["label"]
    serial, ref, mfg = label["serial"], label["ref"], label["mfg_date"]
    return PrefillOut(
        image_id=image.id,
        serial=SuggestedSerial.model_validate(serial),
        ref=SuggestedRef(
            value=ref.get("value"),
            raw=ref.get("raw"),
            allowed=bool(ref.get("allowed")),
            confidence=float(ref.get("confidence") or 0),
            options=options,
        ),
        mfg_date=SuggestedDate(
            value=date.fromisoformat(mfg["value"]) if mfg.get("value") else None,
            raw=mfg.get("raw"),
            confidence=float(mfg.get("confidence") or 0),
        ),
    )


async def read_label(
    db: AsyncSession,
    storage: Storage,
    vision: VisionClient,
    settings: Settings,
    image: VisitImage,
    user: User,
    ip: str | None,
    options: list[str],
) -> dict[str, Any]:
    """Read a LABEL_PHOTO with the vision service once; the reading is stored on the image.

    Used by registration prefill and by the fallback console lookup (E10). Doesn't commit.
    """
    if "label" in image.checks:  # already read (e.g. the page was reloaded): don't OCR again
        return dict(image.checks["label"])
    data = await storage.read(image.storage_key, settings.max_image_bytes)
    try:
        reading = await vision.label(data, image.content_type, options)
    except VisionRejectedError:
        raise AppError(
            "This photo can't be read. Take the label photo again.", code="invalid_image",
            status_code=422,
        ) from None  # fmt: skip
    except VisionUnavailableError:
        raise AppError(
            "Reading the label is temporarily unavailable. Try again, or type the details.",
            code="vision_unavailable", status_code=503,
        ) from None  # fmt: skip

    stored = reading.model_dump(mode="json")
    stored["read_at"] = datetime.now(UTC).isoformat()
    image.checks = {**image.checks, "label": stored}
    serial = reading.serial
    audit.record(
        db, action="image.label_read", entity_type="visit_image", entity_id=image.id,
        actor_id=user.id, ip=ip,
        after={"serial_source": serial.get("source"), "serial_match": serial.get("match"),
               "ref_allowed": reading.ref.get("allowed"),
               "has_mfg_date": bool(reading.mfg_date.get("value"))},
    )  # fmt: skip
    logger.info(
        "label read",
        extra={"image_id": str(image.id), "serial_source": serial.get("source"),
               "serial_match": serial.get("match"), "ref_allowed": reading.ref.get("allowed"),
               "ocr_ms": reading.timings_ms.get("ocr")},
    )  # fmt: skip
    return stored


async def prefill(
    db: AsyncSession,
    storage: Storage,
    vision: VisionClient,
    settings: Settings,
    image_id: uuid.UUID,
    user: User,
    ip: str | None,
) -> PrefillOut:
    options = await allowed_ref_numbers(db)
    image = await own_pending_image(db, image_id, user, ImageKind.LABEL_PHOTO, lock=True)
    await read_label(db, storage, vision, settings, image, user, ip, options)
    await db.commit()
    return _prefill_out(image, options)


# ---------------------------------------------------------------- registration (E8-1, E8-4)


def canonical_ref(submitted: str, options: list[str]) -> tuple[str, bool]:
    """Allowed models are stored in their canonical spelling; anything else as typed (flagged)."""
    cleaned = " ".join(submitted.split())
    for option in options:
        if cleaned.upper() == option.upper():
            return option, True
    return cleaned, False


def corrections(
    suggested: dict[str, str | None], submitted: dict[str, str]
) -> dict[str, dict[str, str | None]]:
    """Fields whose submitted value differs from what was read off the label (server-side)."""
    return {
        field: {"suggested": suggested.get(field), "submitted": value}
        for field, value in submitted.items()
        if (suggested.get(field) or "").upper() != value.upper()
    }


def _out(visit: Visit, asset: Asset, tag: NfcTag | None, hospital: Hospital) -> RegistrationOut:
    return RegistrationOut(
        visit_id=visit.id,
        asset=RegisteredAsset(
            id=asset.id,
            serial_number=asset.serial_number,
            ref_number=asset.ref_number,
            mfg_date=asset.mfg_date,
            status=asset.status,
            hospital=HospitalBrief.model_validate(hospital),
            floor=asset.floor,
            room=asset.room,
            exact_location=asset.exact_location,
            condition=asset.condition,
        ),
        tag=RegisteredTag.model_validate(tag) if tag else None,
        entry_method=visit.entry_method,
        flags=list(visit.validation.get("flags", [])),
        corrected_fields=visit.corrected_fields or {},
    )


async def _existing_submission(
    db: AsyncSession, submission_id: uuid.UUID, user: User
) -> RegistrationOut | None:
    visit = (
        await db.execute(select(Visit).where(Visit.client_submission_id == submission_id))
    ).scalar_one_or_none()
    if visit is None:
        return None
    if visit.user_id != user.id or visit.type != VisitType.REGISTRATION:
        raise ConflictError("This submission ID was already used", code="submission_conflict")
    asset = await db.get(Asset, visit.asset_id)
    tag = await db.get(NfcTag, visit.tag_id) if visit.tag_id else None
    hospital = await db.get(Hospital, asset.hospital_id) if asset and asset.hospital_id else None
    tag_missing = tag is None and visit.entry_method != EntryMethod.MANUAL
    if asset is None or tag_missing or hospital is None:  # pragma: no cover — integrity guard
        raise ConflictError("This submission can't be shown", code="submission_conflict")
    return _out(visit, asset, tag, hospital)


def _image_flags(image: VisitImage, prefix: str) -> list[str]:
    result = image.checks.get("result", {})
    flags = []
    if result.get("blur_ok") is False:
        flags.append(f"{prefix}_blurry")
    if result.get("brightness_ok") is False:
        flags.append(f"{prefix}_exposure")
    if result.get("duplicate"):
        flags.append(f"{prefix}_duplicate")
    return flags


@dataclass(frozen=True, slots=True)
class _Inputs:
    tag: NfcTag | None
    label_image: VisitImage
    photo: VisitImage
    reading: dict[str, Any]
    hospital: Hospital


async def _unassigned_tag(db: AsyncSession, body: RegistrationCreate) -> NfcTag | None:
    if body.entry_method == EntryMethod.MANUAL:
        return None  # registered without a working tag (E10-6)
    if body.tag_code is not None:
        tag = await tags.tag_by_code(db, body.tag_code, lock=True)
        if tag is None:
            raise tags.code_not_found(body.tag_code)
    else:
        tag = (
            await db.execute(
                select(NfcTag)
                .where(NfcTag.token_hash == hash_token(body.tag_token or ""))
                .with_for_update()
            )
        ).scalar_one_or_none()
        if tag is None:
            raise NotFoundError(
                "This tag isn't recognised. Tell your administrator.", code="tag_not_found"
            )
    if tag.status != TagStatus.UNASSIGNED:
        raise ConflictError(
            "This tag is already registered to a console" if tag.status == TagStatus.ACTIVE
            else "This tag was revoked and can't be used",
            code="invalid_tag_state",
        )  # fmt: skip
    return tag


async def _checked_inputs(db: AsyncSession, body: RegistrationCreate, user: User) -> _Inputs:
    """Everything a registration depends on, locked and validated (raises on any problem)."""
    tag = await _unassigned_tag(db, body)
    if body.label_image_id == body.photo_image_id:
        raise ValidationFailedError(
            "Request validation failed",
            details=[
                {"field": "photo_image_id", "message": "Take a separate photo of the console"}
            ],
        )
    label_image = await own_pending_image(
        db, body.label_image_id, user, ImageKind.LABEL_PHOTO, lock=True
    )
    photo = await own_pending_image(db, body.photo_image_id, user, ImageKind.VISIT_PHOTO, lock=True)
    reading: dict[str, Any] | None = label_image.checks.get("label")
    if reading is None:
        raise ValidationFailedError(
            "Request validation failed",
            details=[{"field": "label_image_id", "message": "Read the label photo first"}],
        )

    hospital = await db.get(Hospital, body.hospital_id)
    if hospital is None or (
        hospital.status == HospitalStatus.PENDING_REVIEW and hospital.created_by_id != user.id
    ):
        raise NotFoundError("Hospital not found", code="hospital_not_found")

    taken = (
        await db.execute(
            select(Asset.id).where(func.upper(Asset.serial_number) == body.serial_number)
        )
    ).scalar_one_or_none()
    if taken is not None:
        raise ConflictError(
            "A console with this serial number is already registered. Contact your administrator.",
            code="serial_already_registered",
        )
    return _Inputs(tag, label_image, photo, reading, hospital)


def _flags(
    body: RegistrationCreate,
    inputs: _Inputs,
    ref_allowed: bool,
    suggested: dict[str, str | None],
    corrected: dict[str, dict[str, str | None]],
    weak_accuracy_m: float,
) -> list[str]:
    flags: list[str] = []
    if body.entry_method == EntryMethod.TAG_CODE:
        flags.append("tag_code_entry")
    if body.entry_method == EntryMethod.MANUAL:
        flags.append("registered_without_tag")
    if body.gps_accuracy_m > weak_accuracy_m:
        flags.append("gps_weak")
    if not ref_allowed:
        flags.append("ref_not_allowed")
    if inputs.hospital.status == HospitalStatus.PENDING_REVIEW:
        flags.append("hospital_pending_review")
    if inputs.reading["serial"].get("match") is False:
        flags.append("serial_barcode_ocr_mismatch")
    if "serial_number" in corrected and suggested["serial_number"]:
        flags.append("serial_corrected")
    return (
        flags
        + _image_flags(inputs.label_image, "label_photo")
        + _image_flags(inputs.photo, "photo")
    )


async def register(
    db: AsyncSession,
    body: RegistrationCreate,
    user: User,
    ip: str | None,
    device_info: str | None,
    settings: Settings,
) -> RegistrationOut:
    existing = await _existing_submission(db, body.submission_id, user)
    if existing is not None:
        return existing
    inputs = await _checked_inputs(db, body, user)
    tag, label_image, photo, reading, hospital = (
        inputs.tag, inputs.label_image, inputs.photo, inputs.reading, inputs.hospital,
    )  # fmt: skip

    options = await allowed_ref_numbers(db)
    ref, ref_allowed = canonical_ref(body.ref_number, options)
    suggested = {
        "serial_number": reading["serial"].get("value"),
        "ref_number": reading["ref"].get("value") or reading["ref"].get("raw"),
        "mfg_date": reading["mfg_date"].get("value"),
    }
    corrected = corrections(
        suggested,
        {
            "serial_number": body.serial_number,
            "ref_number": ref,
            "mfg_date": body.mfg_date.isoformat(),
        },
    )

    answers = extra_fields.check_answers(
        await extra_fields.definitions(db), "registration", body.extra
    )
    weak = (await verification_rules(db)).weak_accuracy_m  # admin setting "location"
    flags = _flags(body, inputs, ref_allowed, suggested, corrected, weak)

    now = datetime.now(UTC)
    asset = Asset(
        id=uuid.uuid4(),
        serial_number=body.serial_number,
        ref_number=ref,
        mfg_date=body.mfg_date,
        hospital_id=hospital.id,
        status=AssetStatus.PENDING_VERIFICATION,
        baseline_lat=body.lat,
        baseline_lng=body.lng,
        floor=body.floor,
        room=body.room,
        exact_location=body.exact_location,
        condition=body.condition,
        registered_by_id=user.id,
        registered_at=now,
        last_visit_at=now,
        extra=answers,
    )
    db.add(asset)
    await db.flush()

    if tag is not None:
        tag.status = TagStatus.ACTIVE
        tag.asset_id = asset.id
        tag.assigned_by_id = user.id
        tag.assigned_at = now

    visit = Visit(
        id=uuid.uuid4(),
        asset_id=asset.id,
        tag_id=tag.id if tag else None,
        user_id=user.id,
        type=VisitType.REGISTRATION,
        entry_method=body.entry_method,
        manual_reason=body.manual_reason,
        status=VisitStatus.PENDING,
        client_captured_at=body.captured_at,
        lat=body.lat,
        lng=body.lng,
        gps_accuracy_m=body.gps_accuracy_m,
        hospital_id=hospital.id,
        floor=body.floor,
        room=body.room,
        exact_location=body.exact_location,
        condition=body.condition,
        observations=body.observations,
        ocr_raw=reading,
        ocr_fields=suggested,
        corrected_fields=corrected or None,
        validation={"flags": flags},
        extra=answers,
        device_info=(device_info or "")[:300] or None,
        ip=ip,
        client_submission_id=body.submission_id,
    )
    db.add(visit)
    await db.flush()
    label_image.visit_id = visit.id
    photo.visit_id = visit.id

    audit.record(
        db, action="asset.registered", entity_type="asset", entity_id=asset.id, actor_id=user.id,
        ip=ip, after={"serial_number": asset.serial_number, "ref_number": ref,
                      "hospital_id": str(hospital.id), "tag": tag.code if tag else None,
                      "flags": flags},
    )  # fmt: skip
    if tag is not None:
        audit.record(
            db, action="tag.assigned", entity_type="nfc_tag", entity_id=tag.id,
            actor_id=user.id, ip=ip, before={"status": "UNASSIGNED"},
            after={"status": "ACTIVE", "asset_id": str(asset.id), "via": "registration"},
        )  # fmt: skip
    audit.record(
        db, action="visit.created", entity_type="visit", entity_id=visit.id, actor_id=user.id,
        ip=ip, after={"type": "REGISTRATION", "asset_id": str(asset.id),
                      "entry_method": body.entry_method.value},
    )  # fmt: skip
    if any(c["suggested"] for c in corrected.values()):
        audit.record(
            db, action="registration.fields_corrected", entity_type="visit", entity_id=visit.id,
            actor_id=user.id, ip=ip, after=corrected,
        )  # fmt: skip
    try:
        await db.flush()  # a duplicate serial surfaces here, before alerts are raised
        # Review flags become alerts in the same transaction (E11-7).
        await raise_for_registration(
            db, settings, visit=visit, asset=asset, flags=flags, user=user, now=now, ip=ip
        )
        await db.commit()
    except IntegrityError:
        await db.rollback()
        again = await _existing_submission(db, body.submission_id, user)
        if again is not None:  # the same submission raced itself
            return again
        raise ConflictError(
            "A console with this serial number is already registered. Contact your administrator.",
            code="serial_already_registered",
        ) from None
    logger.info(
        "console registered",
        extra={"asset_id": str(asset.id), "tag": tag.code if tag else None,
               "entry_method": body.entry_method.value, "user_id": str(user.id),
               "flags": flags, "corrected": sorted(corrected)},
    )  # fmt: skip
    return _out(visit, asset, tag, hospital)


async def cleanup_unattached(db: AsyncSession, storage: Storage, older_than_hours: int) -> int:
    """Delete photos uploaded but never attached to a visit (abandoned drafts, test uploads)."""
    cutoff = datetime.now(UTC).timestamp() - older_than_hours * 3600
    rows = (
        (
            await db.execute(
                select(VisitImage).where(
                    VisitImage.visit_id.is_(None),
                    VisitImage.created_at < datetime.fromtimestamp(cutoff, UTC),
                )
            )
        )
        .scalars()
        .all()
    )
    for image in rows:
        await storage.delete(image.storage_key)
        audit.record(
            db, action="image.deleted_unattached", entity_type="visit_image", entity_id=image.id,
            actor_id=None, after={"kind": image.kind.value, "age_hours_min": older_than_hours},
        )  # fmt: skip
        await db.delete(image)
    await db.commit()
    logger.info("unattached images cleaned up", extra={"count": len(rows)})
    return len(rows)
