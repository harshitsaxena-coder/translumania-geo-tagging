"""Issue pre-signed upload slots (E6-1); completion and checks live here too (E6-2)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import cast, func, or_, select, text
from sqlalchemy.dialects.postgresql import BIT
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    AppError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationFailedError,
)
from app.core.logging import get_logger
from app.core.rules import ImageQualityRules, image_quality_rules
from app.core.security import UploadTicket, create_upload_ticket, decode_upload_ticket
from app.core.storage import Storage
from app.core.vision import (
    QualityReport,
    VisionClient,
    VisionRejectedError,
    VisionUnavailableError,
)
from app.models import User, VisitImage
from app.models.enums import ImageKind
from app.modules.audit import service as audit
from app.modules.uploads.schemas import (
    IMAGE_TYPES,
    DuplicateMatch,
    ImageChecks,
    ImageOut,
    UploadRequest,
    UploadSlot,
)

logger = get_logger("uploads")


def new_key(kind: str, content_type: str, now: datetime) -> str:
    """Server-chosen object key: kind/yyyy/mm/<random>.<ext> (never client-controlled)."""
    prefix = kind.lower().replace("_", "-")
    return f"{prefix}/{now:%Y/%m}/{uuid.uuid4().hex}.{IMAGE_TYPES[content_type]}"


def issue_slot(storage: Storage, settings: Settings, body: UploadRequest, user: User) -> UploadSlot:
    if body.size_bytes > settings.max_image_bytes:
        limit_mb = settings.max_image_bytes / (1024 * 1024)
        raise ValidationFailedError(
            "Request validation failed",
            details=[{"field": "size_bytes", "message": f"Image is larger than {limit_mb:g} MB"}],
        )
    now = datetime.now(UTC)
    key = new_key(body.kind.value, body.content_type, now)
    ticket = create_upload_ticket(
        settings,
        UploadTicket(user.id, key, body.content_type, body.size_bytes, body.kind.value),
        storage.upload_ttl_seconds,
    )
    logger.info(
        "upload slot issued",
        extra={"user_id": str(user.id), "kind": body.kind.value, "size_bytes": body.size_bytes,
               "key": key},
    )  # fmt: skip
    return UploadSlot(
        key=key,
        upload_url=storage.presign_put(key, body.content_type, body.size_bytes),
        headers={"Content-Type": body.content_type},
        expires_at=now + timedelta(seconds=storage.upload_ttl_seconds),
        ticket=ticket,
    )


# ---------------------------------------------------------------- completion (E6-2, E6-3)


def _invalid(code: str, message: str, status_code: int = 422) -> AppError:
    return AppError(message, code=code, status_code=status_code)


def _warnings(checks: ImageChecks, report: QualityReport, rules: ImageQualityRules) -> list[str]:
    out: list[str] = []
    if not checks.blur_ok:
        out.append("The photo is blurry. Hold the phone steady and retake it.")
    if not checks.brightness_ok:
        out.append(
            "The photo is too dark. Turn on more light or move closer and retake it."
            if report.brightness < rules.min_brightness
            else "The photo is overexposed (glare). Change the angle and retake it."
        )
    if checks.duplicate is not None:
        out.append("This photo was already uploaded before. Take a new photo on site.")
    return out


async def _find_duplicate(
    db: AsyncSession, sha256: str, phash: int, max_distance: int
) -> DuplicateMatch | None:
    """Same bytes, or a perceptually near-identical photo, anywhere in the system (E6-3)."""
    distance = func.bit_count(cast(VisitImage.phash.op("#")(phash), BIT(64)))
    row = (
        await db.execute(
            select(VisitImage.id, (VisitImage.sha256 == sha256).label("exact"), distance)
            .where(
                or_(
                    VisitImage.sha256 == sha256,
                    VisitImage.phash.is_not(None) & (distance <= max_distance),
                )
            )
            .order_by(text("exact DESC"), distance)
            .limit(1)
        )
    ).first()
    if row is None:
        return None
    return DuplicateMatch(image_id=row[0], exact=bool(row[1]), distance=int(row[2] or 0))


def _to_out(image: VisitImage, rules: ImageQualityRules) -> ImageOut:
    checks = ImageChecks.model_validate(image.checks["result"])
    report = QualityReport.model_validate(image.checks["report"])
    return ImageOut(
        id=image.id,
        key=image.storage_key,
        kind=image.kind,
        size_bytes=image.size_bytes,
        width=image.width,
        height=image.height,
        blur_score=image.blur_score,
        brightness=image.brightness,
        checks=checks,
        warnings=_warnings(checks, report, rules),
    )


async def complete(
    db: AsyncSession,
    storage: Storage,
    vision: VisionClient,
    settings: Settings,
    ticket_token: str,
    user: User,
    ip: str | None,
) -> ImageOut:
    ticket = decode_upload_ticket(settings, ticket_token)
    if ticket is None:
        raise _invalid("invalid_ticket", "This upload has expired or is invalid. Upload again.")
    if ticket.user_id != user.id:
        raise PermissionDeniedError("This upload belongs to someone else")
    rules = await image_quality_rules(db)

    existing = (
        await db.execute(select(VisitImage).where(VisitImage.storage_key == ticket.key))
    ).scalar_one_or_none()
    if existing is not None:  # idempotent: the phone retried after a dropped response
        return _to_out(existing, rules)

    stored = await storage.head(ticket.key)
    if stored is None:
        raise _invalid("upload_not_found", "The photo hasn't arrived yet. Upload it again.", 409)
    if stored.size_bytes != ticket.size_bytes or stored.content_type != ticket.content_type:
        await storage.delete(ticket.key)
        raise _invalid("upload_mismatch", "The uploaded file doesn't match. Upload it again.")

    data = await storage.read(ticket.key, settings.max_image_bytes)
    try:
        report = await vision.quality(data, ticket.content_type)
    except VisionRejectedError as exc:
        await storage.delete(ticket.key)
        logger.info("upload rejected by vision", extra={"key": ticket.key, "code": exc.code})
        raise _invalid(
            "invalid_image", "This file isn't a usable photo. Take the photo again."
        ) from None
    except VisionUnavailableError:
        raise _invalid(
            "vision_unavailable", "Photo checks are temporarily unavailable. Try again.", 503
        ) from None

    phash = int(report.phash, 16)
    checks = ImageChecks(
        blur_ok=report.blur_score >= rules.min_blur_score,
        brightness_ok=rules.min_brightness <= report.brightness <= rules.max_brightness,
        duplicate=await _find_duplicate(
            db, report.sha256, to_signed64(phash), rules.duplicate_phash_distance
        ),
    )
    image = VisitImage(
        id=uuid.uuid4(),
        visit_id=None,  # pending until a registration/visit attaches it (E8/E9)
        uploaded_by_id=user.id,
        kind=ImageKind(ticket.kind),
        storage_key=ticket.key,
        content_type=ticket.content_type,
        size_bytes=report.size_bytes,
        sha256=report.sha256,
        phash=to_signed64(phash),
        blur_score=report.blur_score,
        brightness=report.brightness,
        width=report.width,
        height=report.height,
        exif_taken_at=report.exif_taken_at,
        checks={
            "result": checks.model_dump(mode="json"),
            "report": report.model_dump(mode="json"),
            "rules": {"min_blur_score": rules.min_blur_score,
                      "duplicate_phash_distance": rules.duplicate_phash_distance},
        },
    )  # fmt: skip
    db.add(image)
    audit.record(
        db,
        action="image.uploaded",
        entity_type="visit_image",
        entity_id=image.id,
        actor_id=user.id,
        ip=ip,
        after={
            "kind": ticket.kind,
            "size_bytes": report.size_bytes,
            "blur_ok": checks.blur_ok,
            "brightness_ok": checks.brightness_ok,
            "duplicate_of": str(checks.duplicate.image_id) if checks.duplicate else None,
        },
    )
    try:
        await db.commit()
    except IntegrityError:  # two concurrent completions of the same upload
        await db.rollback()
        winner = (
            await db.execute(select(VisitImage).where(VisitImage.storage_key == ticket.key))
        ).scalar_one()
        return _to_out(winner, rules)
    logger.info(
        "image uploaded",
        extra={"image_id": str(image.id), "kind": ticket.kind, "blur_ok": checks.blur_ok,
               "duplicate": checks.duplicate is not None, "user_id": str(user.id)},
    )  # fmt: skip
    return _to_out(image, rules)


def to_signed64(value: int) -> int:
    """Unsigned 64-bit pHash → signed BIGINT (same bits)."""
    return value - (1 << 64) if value >= (1 << 63) else value


async def own_pending_image(
    db: AsyncSession, image_id: uuid.UUID, user: User, kind: ImageKind, *, lock: bool = False
) -> VisitImage:
    """A photo the user uploaded that no visit uses yet, of the expected kind (else raises)."""
    stmt = select(VisitImage).where(VisitImage.id == image_id)
    if lock:
        stmt = stmt.with_for_update()
    image = (await db.execute(stmt)).scalar_one_or_none()
    if image is None or image.uploaded_by_id != user.id:
        raise NotFoundError("Photo not found. Take it again.", code="image_not_found")
    if image.visit_id is not None:
        raise ConflictError("This photo is already used by another visit", code="image_in_use")
    if image.kind != kind:
        raise ValidationFailedError(
            "Request validation failed",
            details=[{"field": "image_id", "message": f"Expected a {kind.value} photo"}],
        )
    return image
