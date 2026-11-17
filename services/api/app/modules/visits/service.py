"""Engineer verification visits (E9-1) with the validation engine (E11-1/3/5/6).

``create_visit`` is one transaction: the tag (by token hash, locked) must be ACTIVE on a console
that isn't retired; the photo must be the engineer's own pending VISIT_PHOTO. The rules run
against the console's master data, the visit is stored with every rule result, the photo is
attached, and the console's status/dates are updated. Master data (floor, room) is *not*
changed by a visit that needs review: an administrator accepts changes (E11-8). Resubmitting the
same ``submission_id`` returns the first result.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import extra_fields
from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError
from app.core.logging import get_logger
from app.core.rules import allowed_ref_numbers, verification_rules
from app.core.security import hash_token
from app.core.storage import Storage
from app.core.vision import VisionClient
from app.models import Asset, NfcTag, User, Visit, VisitImage
from app.models.enums import (
    AssetStatus,
    EntryMethod,
    ImageKind,
    TagStatus,
    VisitStatus,
    VisitType,
)
from app.modules.alerts.generation import raise_for_visit
from app.modules.audit import service as audit
from app.modules.registrations.service import read_label
from app.modules.tags import service as tags
from app.modules.uploads.service import own_pending_image
from app.modules.validation.rules import VisitContext, evaluate, outcome, serial_matches
from app.modules.visits.schemas import RuleResultOut, VisitAsset, VisitCreate, VisitOut

logger = get_logger("visits")

_ASSET_STATUS = {
    VisitStatus.VERIFIED: AssetStatus.VERIFIED,
    VisitStatus.NEEDS_REVIEW: AssetStatus.NEEDS_REVIEW,
    VisitStatus.EXCEPTION: AssetStatus.EXCEPTION,
}


def _out(visit: Visit, asset: Asset, tag_code: str | None) -> VisitOut:
    rules: list[dict[str, Any]] = visit.validation.get("rules", [])
    return VisitOut(
        visit_id=visit.id,
        outcome=visit.status,
        distance_m=visit.distance_m,
        # Details stay in the stored record for the dashboard; the engineer sees the message.
        results=[
            RuleResultOut(rule=r["rule"], result=r["result"], message=r["message"]) for r in rules
        ],
        asset=VisitAsset.model_validate(asset),
        entry_method=visit.entry_method,
        tag_code=tag_code,
    )


async def _existing(db: AsyncSession, submission_id: uuid.UUID, user: User) -> VisitOut | None:
    visit = (
        await db.execute(select(Visit).where(Visit.client_submission_id == submission_id))
    ).scalar_one_or_none()
    if visit is None:
        return None
    if visit.user_id != user.id or visit.type != VisitType.VERIFICATION:
        raise ConflictError("This submission ID was already used", code="submission_conflict")
    asset = await db.get(Asset, visit.asset_id)
    if asset is None:  # pragma: no cover — integrity guard
        raise ConflictError("This submission can't be shown", code="submission_conflict")
    return _out(visit, asset, await _active_tag_code(db, asset.id))


async def _active_tag_code(db: AsyncSession, asset_id: uuid.UUID) -> str | None:
    return (
        await db.execute(
            select(NfcTag.code).where(
                NfcTag.asset_id == asset_id, NfcTag.status == TagStatus.ACTIVE
            )
        )
    ).scalar_one_or_none()


async def _fallback_asset(db: AsyncSession, asset_id: uuid.UUID) -> Asset:
    """Console picked without the tag (label scan or nearby list), locked like a tag tap."""
    asset = await db.get(Asset, asset_id, with_for_update=True)
    if asset is None:
        raise NotFoundError("Console not found", code="asset_not_found")
    if asset.status == AssetStatus.RETIRED:
        raise ConflictError("This console has been retired", code="asset_retired")
    return asset


async def _manual_counts(
    db: AsyncSession, user: User, asset: Asset, since: datetime
) -> tuple[int, int]:
    """Earlier nearby-list picks in the window: by this engineer, and on this console."""
    manual = (Visit.entry_method == EntryMethod.MANUAL) & (Visit.created_at >= since)
    by_user = await db.scalar(select(func.count()).where(manual, Visit.user_id == user.id))
    on_console = await db.scalar(select(func.count()).where(manual, Visit.asset_id == asset.id))
    return int(by_user or 0), int(on_console or 0)


async def _active_tag_and_asset(db: AsyncSession, body: VisitCreate) -> tuple[NfcTag, Asset]:
    if body.tag_code is not None:  # typed from the printed label (E10-5)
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
    if tag.status != TagStatus.ACTIVE or tag.asset_id is None:
        raise ConflictError(
            "This tag isn't linked to a console. Ask the sales team to register it."
            if tag.status == TagStatus.UNASSIGNED
            else "This tag was replaced or revoked.",
            code="invalid_tag_state",
        )
    asset = await db.get(Asset, tag.asset_id, with_for_update=True)
    if asset is None:  # pragma: no cover — FK guarantees it
        raise NotFoundError("Console not found", code="asset_not_found")
    if asset.status == AssetStatus.RETIRED:
        raise ConflictError("This console has been retired", code="asset_retired")
    return tag, asset


async def _identify(db: AsyncSession, body: VisitCreate) -> tuple[NfcTag | None, Asset]:
    """The console, by its tag (tapped, or its code typed) or (fallback) by id. Every path locks
    the console row, which serialises concurrent retries of one submission."""
    if body.entry_method in (EntryMethod.NFC, EntryMethod.TAG_CODE):
        return await _active_tag_and_asset(db, body)
    if body.asset_id is None:  # pragma: no cover — VisitCreate guarantees one identification
        raise NotFoundError("Console not found", code="asset_not_found")
    return None, await _fallback_asset(db, body.asset_id)


async def _label_check(
    db: AsyncSession,
    body: VisitCreate,
    asset: Asset,
    user: User,
    ip: str | None,
    storage: Storage,
    vision: VisionClient,
    settings: Settings,
) -> tuple[VisitImage | None, str | None, bool | None]:
    """Label scans: the server reads the label photo and compares its serial with the console."""
    if body.entry_method != EntryMethod.LABEL_SCAN or body.label_image_id is None:
        return None, None, None
    image = await own_pending_image(db, body.label_image_id, user, ImageKind.LABEL_PHOTO, lock=True)
    reading = await read_label(
        db, storage, vision, settings, image, user, ip, await allowed_ref_numbers(db)
    )
    serial = (reading.get("serial") or {}).get("value")
    return image, serial, serial_matches(serial, asset.serial_number)


async def create_visit(
    db: AsyncSession,
    body: VisitCreate,
    user: User,
    ip: str | None,
    device_info: str | None,
    *,
    storage: Storage,
    vision: VisionClient,
    settings: Settings,
) -> VisitOut:
    existing = await _existing(db, body.submission_id, user)
    if existing is not None:
        return existing

    tag, asset = await _identify(db, body)
    # Re-check now that any earlier attempt of this submission has committed, so a retry returns
    # that result instead of failing.
    existing = await _existing(db, body.submission_id, user)
    if existing is not None:
        await db.rollback()  # release the locks
        return existing
    photo = await own_pending_image(db, body.photo_image_id, user, ImageKind.VISIT_PHOTO, lock=True)

    label_image, label_serial, serial_match = await _label_check(
        db, body, asset, user, ip, storage, vision, settings
    )

    answers = extra_fields.check_answers(
        await extra_fields.definitions(db), "verification", body.extra
    )
    now = datetime.now(UTC)
    rules = await verification_rules(db)
    manual_by_user, manual_on_console = (
        await _manual_counts(db, user, asset, now - timedelta(days=rules.manual_window_days))
        if body.entry_method == EntryMethod.MANUAL
        else (0, 0)
    )
    ctx = VisitContext(
        baseline_lat=asset.baseline_lat,
        baseline_lng=asset.baseline_lng,
        geofence_radius_m=asset.geofence_radius_m,
        floor=asset.floor,
        room=asset.room,
        lat=body.lat,
        lng=body.lng,
        accuracy_m=body.gps_accuracy_m,
        new_floor=body.floor,
        new_room=body.room,
        condition=body.condition,
        photo_checks=photo.checks,
        photo_uploaded_at=photo.created_at,
        now=now,
        rules=rules,
        entry_method=body.entry_method,
        manual_reason=body.manual_reason,
        label_serial=label_serial,
        serial_match=serial_match,
        manual_by_user=manual_by_user,
        manual_on_console=manual_on_console,
    )
    results = evaluate(ctx)
    status = outcome(results)
    geo = next(r for r in results if r.rule == "geo_fence")
    distance = geo.details.get("distance_m")

    visit = Visit(
        id=uuid.uuid4(),
        asset_id=asset.id,
        tag_id=tag.id if tag else None,  # set when the tag identified the console (tap or code)
        user_id=user.id,
        type=VisitType.VERIFICATION,
        entry_method=body.entry_method,
        manual_reason=body.manual_reason,
        serial_match=serial_match,
        status=status,
        client_captured_at=body.captured_at,
        lat=body.lat,
        lng=body.lng,
        gps_accuracy_m=body.gps_accuracy_m,
        distance_m=distance,
        hospital_id=asset.hospital_id,
        floor=body.floor,
        room=body.room,
        exact_location=body.exact_location,
        condition=body.condition,
        observations=body.observations,
        extra=answers,
        validation={
            "outcome": status.value,
            "rules": [
                {"rule": r.rule, "result": r.result, "message": r.message, "details": r.details}
                for r in results
            ],
        },
        device_info=(device_info or "")[:300] or None,
        ip=ip,
        client_submission_id=body.submission_id,
    )
    db.add(visit)
    await db.flush()
    photo.visit_id = visit.id
    if label_image is not None:
        label_image.visit_id = visit.id

    before_status = asset.status
    asset.last_visit_at = now
    asset.status = _ASSET_STATUS[status]
    if status == VisitStatus.VERIFIED:
        asset.last_verified_at = now
        if body.exact_location and body.exact_location != asset.exact_location:
            # Free-text detail only; floor/room changes always go to review instead.
            audit.record(
                db, action="asset.updated", entity_type="asset", entity_id=asset.id,
                actor_id=user.id, ip=ip, before={"exact_location": asset.exact_location},
                after={"exact_location": body.exact_location, "via": "verification"},
            )  # fmt: skip
            asset.exact_location = body.exact_location

    problems = [r.rule for r in results if r.result != "pass"]
    audit.record(
        db, action="visit.created", entity_type="visit", entity_id=visit.id, actor_id=user.id,
        ip=ip, after={"type": "VERIFICATION", "asset_id": str(asset.id), "outcome": status.value,
                      "entry_method": body.entry_method.value, "serial_match": serial_match,
                      "problems": problems, "distance_m": distance},
    )  # fmt: skip
    if before_status != asset.status:
        audit.record(
            db, action="asset.status_changed", entity_type="asset", entity_id=asset.id,
            actor_id=user.id, ip=ip, before={"status": before_status.value},
            after={"status": asset.status.value, "visit_id": str(visit.id)},
        )  # fmt: skip
    # Problems become alerts for the administrator, in the same transaction (E11-7).
    await raise_for_visit(
        db, settings, visit=visit, asset=asset, results=results, user=user, rules=rules,
        now=now, ip=ip,
    )  # fmt: skip
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        again = await _existing(db, body.submission_id, user)
        if again is not None:
            return again
        raise  # pragma: no cover — no other unique constraint can fail here
    logger.info(
        "visit recorded",
        extra={"visit_id": str(visit.id), "asset_id": str(asset.id), "outcome": status.value,
               "entry_method": body.entry_method.value, "problems": problems,
               "user_id": str(user.id)},
    )  # fmt: skip
    return _out(visit, asset, tag.code if tag else await _active_tag_code(db, asset.id))
