"""NFC tags: creation, resolution and lifecycle.

Token handling (security-critical)
----------------------------------
A tag's URL is ``{GEO_TAG_BASE_URL}/t/{token}`` with a 128-bit random token. Only the token's
SHA-256 hash is stored. The plaintext exists once, in the batch-creation response (or the CLI's
CSV file) so the tags can be written, and must never reach logs, audit entries or error
messages: functions here log and audit tag ids and codes only.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Environment, Settings
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.core.logging import get_logger
from app.core.schemas import Page, PageParams
from app.core.security import hash_token, new_tag_token
from app.models import Asset, NfcTag, User
from app.models.enums import AssetStatus, Role, TagStatus
from app.modules.audit import service as audit
from app.modules.tags.schemas import (
    AssetSummary,
    CreatedTag,
    NextAction,
    ResolveOutcome,
    TagBatchOut,
    TagOut,
    TagRef,
    TagResolveOut,
)

logger = get_logger("tags")

CODE_PREFIX = "TG-"
# What people type for a printed code: "TG-0012", "tg 12", "TG12" or just "12".
CODE_INPUT = re.compile(r"(?:TG)?[\s-]*0*(\d{1,7})", re.IGNORECASE)


def format_code(number: int) -> str:
    """Human-readable label printed next to the tag: TG-0001 ... TG-9999, TG-10000 ..."""
    return f"{CODE_PREFIX}{number:04d}"


def tag_url(settings: Settings, token: str) -> str:
    return f"{settings.tag_base_url}/t/{token}"


MESSAGES: dict[ResolveOutcome, str] = {
    "ready_to_register": "New tag. Register the console it is attached to.",
    "ready_to_verify": "Console found. Start the verification visit.",
    "already_registered": "This console is already registered. Service engineers verify it on visits.",
    "not_registered": "This tag isn't registered to a console yet. Ask the sales team to register it.",
    "asset_retired": "This console has been retired. Tell your administrator if it is still in use.",
    "tag_revoked": "This tag was replaced or revoked. Tell your administrator so it can be removed.",
    "view_only": "Tag details only. Manage tags and consoles in the admin dashboard.",
}


def decide(
    tag_status: TagStatus, asset_status: AssetStatus | None, role: Role
) -> tuple[NextAction, ResolveOutcome]:
    """What a user with ``role`` can do after tapping a tag (pure: tested exhaustively)."""
    if tag_status == TagStatus.REVOKED:
        return "none", "tag_revoked"
    if role in (Role.ADMIN, Role.VIEWER):
        return "none", "view_only"
    if tag_status == TagStatus.UNASSIGNED:
        return (
            ("register", "ready_to_register") if role == Role.SALES else ("none", "not_registered")
        )
    # ACTIVE
    if asset_status == AssetStatus.RETIRED:
        return "none", "asset_retired"
    return (
        ("verify", "ready_to_verify") if role == Role.ENGINEER else ("none", "already_registered")
    )


def normalise_code(text_: str) -> str | None:
    """The printed TG code as typed ("tg 12", "TG-0012", "12") → canonical "TG-0012"."""
    match = CODE_INPUT.fullmatch(text_.strip())
    if match is None:
        return None
    return format_code(int(match.group(1)))


async def _answer(
    db: AsyncSession, tag: NfcTag, user: User, ip: str | None, via: str
) -> TagResolveOut:
    """What ``user`` can do with ``tag`` (found by tap or by typed code); audited."""
    asset = tag.asset
    next_action, outcome = decide(tag.status, asset.status if asset else None, user.role)
    # Field staff see console details only where they act on it (or need to recognise it).
    show_asset = asset is not None and (
        outcome in ("ready_to_verify", "already_registered", "view_only")
    )
    audit.record(
        db,
        action="tag.resolved",
        entity_type="nfc_tag",
        entity_id=tag.id,
        actor_id=user.id,
        ip=ip,
        after={"code": tag.code, "outcome": outcome, "role": user.role.value, "via": via},
    )
    await db.commit()
    logger.info(
        "tag resolved",
        extra={
            "tag_id": str(tag.id),
            "code": tag.code,
            "outcome": outcome,
            "via": via,
            "user_id": str(user.id),
        },
    )
    return TagResolveOut(
        tag=TagRef.model_validate(tag),
        asset=AssetSummary.model_validate(asset) if show_asset else None,
        next_action=next_action,
        outcome=outcome,
        message=MESSAGES[outcome],
    )


async def _unknown(db: AsyncSession, user: User, ip: str | None, action: str) -> None:
    audit.record(
        db, action=action, entity_type="nfc_tag", entity_id=None, actor_id=user.id, ip=ip,
        after={"role": user.role.value},
    )  # fmt: skip
    await db.commit()


async def resolve(db: AsyncSession, token: str, user: User, ip: str | None) -> TagResolveOut:
    tag = (
        await db.execute(
            select(NfcTag)
            .where(NfcTag.token_hash == hash_token(token))
            .options(selectinload(NfcTag.asset).selectinload(Asset.hospital))
        )
    ).scalar_one_or_none()
    if tag is None:
        await _unknown(db, user, ip, "tag.resolve_unknown")
        logger.warning("unknown tag token", extra={"user_id": str(user.id)})
        raise NotFoundError(
            "This tag isn't recognised. Tell your administrator.", code="tag_not_found"
        )
    return await _answer(db, tag, user, ip, "nfc")


async def tag_by_code(db: AsyncSession, code: str, *, lock: bool = False) -> NfcTag | None:
    """The tag with this printed code (typed by field staff when the phone can't read the tag)."""
    canonical = normalise_code(code)
    if canonical is None:
        return None
    stmt = select(NfcTag).where(NfcTag.code == canonical)
    stmt = stmt.with_for_update() if lock else stmt.options(_with_asset())
    return (await db.execute(stmt)).scalar_one_or_none()


def code_not_found(code: str) -> NotFoundError:
    shown = normalise_code(code) or "that code"
    return NotFoundError(
        f"No tag with {shown} exists. Check the code printed next to the tag.",
        code="tag_not_found",
    )


async def lookup(db: AsyncSession, code: str, user: User, ip: str | None) -> TagResolveOut:
    """Like a tag tap, but the tag is found by its printed TG code (E10-5). Visits started this
    way are always reviewed by an administrator, because codes are sequential and guessable."""
    tag = await tag_by_code(db, code)
    if tag is None:
        await _unknown(db, user, ip, "tag.lookup_unknown")
        logger.warning("unknown tag code", extra={"user_id": str(user.id)})
        raise code_not_found(code)
    return await _answer(db, tag, user, ip, "code")


async def create_batch(
    db: AsyncSession, settings: Settings, count: int, actor_id: uuid.UUID | None, ip: str | None
) -> TagBatchOut:
    numbers = sorted(
        (
            await db.execute(
                text("SELECT nextval('nfc_tag_code_seq') FROM generate_series(1, :n)"),
                {"n": count},
            )
        ).scalars()
    )
    created: list[tuple[NfcTag, str]] = []
    for number in numbers:
        token = new_tag_token()
        tag = NfcTag(id=uuid.uuid4(), code=format_code(number), token_hash=hash_token(token))
        db.add(tag)
        created.append((tag, token))
    await db.flush()

    for tag, _ in created:
        audit.record(
            db,
            action="tag.created",
            entity_type="nfc_tag",
            entity_id=tag.id,
            actor_id=actor_id,
            ip=ip,
            after={"code": tag.code, "status": "UNASSIGNED", "batch_size": count},
        )
    await db.commit()

    first, last = created[0][0].code, created[-1][0].code
    test_tags = settings.environment != Environment.PRODUCTION
    logger.info(
        "tag batch created",
        extra={
            "count": count,
            "first_code": first,
            "last_code": last,
            "test_tags": test_tags,
            "actor_id": str(actor_id) if actor_id else None,
        },
    )
    return TagBatchOut(
        count=count,
        first_code=first,
        last_code=last,
        test_tags=test_tags,
        tag_base_url=settings.tag_base_url,
        tags=[CreatedTag(id=t.id, code=t.code, url=tag_url(settings, tok)) for t, tok in created],
    )


# ---------------------------------------------------------------- lifecycle (E4-3)
#
# UNASSIGNED -> ACTIVE -> REVOKED, or UNASSIGNED -> REVOKED. REVOKED is final: a tag is never
# reused. Row locks (tag, and the asset when binding) serialise concurrent changes; the partial
# unique index on (asset_id) WHERE status = 'ACTIVE' is the last line of defence.


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _with_asset() -> Any:
    return selectinload(NfcTag.asset).selectinload(Asset.hospital)


async def list_tags(
    db: AsyncSession, page: PageParams, status: TagStatus | None, q: str | None
) -> Page[TagOut]:
    filters = []
    if status is not None:
        filters.append(NfcTag.status == status)
    if q:
        pattern = f"%{_escape_like(q.strip().lower())}%"
        serial_match = select(Asset.id).where(
            func.lower(Asset.serial_number).like(pattern, escape="\\")
        )
        filters.append(
            or_(
                func.lower(NfcTag.code).like(pattern, escape="\\"),
                NfcTag.asset_id.in_(serial_match),
            )
        )
    total = (
        await db.execute(select(func.count()).select_from(NfcTag).where(*filters))
    ).scalar_one()
    rows = (
        await db.execute(
            select(NfcTag)
            .where(*filters)
            .options(_with_asset())
            # TG-9999 before TG-10000: order by length first, then text.
            .order_by(func.length(NfcTag.code), NfcTag.code)
            .limit(page.limit)
            .offset(page.offset)
        )
    ).scalars()
    return Page(
        items=[TagOut.model_validate(t) for t in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


async def get_tag(db: AsyncSession, tag_id: uuid.UUID, *, lock: bool = False) -> NfcTag:
    stmt = select(NfcTag).where(NfcTag.id == tag_id).options(_with_asset())
    if lock:
        stmt = stmt.with_for_update(of=NfcTag)
    tag = (await db.execute(stmt)).scalar_one_or_none()
    if tag is None:
        raise NotFoundError("Tag not found", code="tag_not_found")
    return tag


async def _bindable_asset(db: AsyncSession, asset_id: uuid.UUID) -> Asset:
    asset = (
        await db.execute(select(Asset).where(Asset.id == asset_id).with_for_update())
    ).scalar_one_or_none()
    if asset is None:
        raise NotFoundError("Console not found", code="asset_not_found")
    if asset.status == AssetStatus.RETIRED:
        raise ConflictError("This console is retired", code="asset_retired")
    return asset


def _invalid_state(tag: NfcTag, expected: str) -> ConflictError:
    return ConflictError(
        f"Tag {tag.code} is {tag.status.value}; it must be {expected} for this action",
        code="invalid_tag_state",
    )


async def _reload(db: AsyncSession, tag_id: uuid.UUID) -> TagOut:
    db.expire_all()
    return TagOut.model_validate(await get_tag(db, tag_id))


async def _bind(
    db: AsyncSession, tag: NfcTag, asset_id: uuid.UUID, actor: User, ip: str | None, via: str
) -> Asset:
    """Activate a locked UNASSIGNED tag on a console that has no active tag, and audit it."""
    if tag.status != TagStatus.UNASSIGNED:
        raise _invalid_state(tag, "UNASSIGNED")
    asset = await _bindable_asset(db, asset_id)  # row lock serialises binds to one console
    active = (
        await db.execute(
            select(NfcTag.code).where(
                NfcTag.asset_id == asset.id, NfcTag.status == TagStatus.ACTIVE
            )
        )
    ).scalar_one_or_none()
    if active is not None:
        raise ConflictError(
            f"This console already has active tag {active}; use replace instead",
            code="asset_has_active_tag",
        )
    tag.status = TagStatus.ACTIVE
    tag.asset_id = asset.id
    tag.assigned_by_id = actor.id
    tag.assigned_at = datetime.now(UTC)
    audit.record(
        db,
        action="tag.assigned",
        entity_type="nfc_tag",
        entity_id=tag.id,
        actor_id=actor.id,
        ip=ip,
        before={"status": "UNASSIGNED"},
        after={"status": "ACTIVE", "asset_id": str(asset.id), "serial": asset.serial_number,
               "via": via},
    )  # fmt: skip
    await db.commit()
    logger.info(
        "tag assigned",
        extra={"tag_id": str(tag.id), "code": tag.code, "asset_id": str(asset.id),
               "actor_id": str(actor.id), "via": via},
    )  # fmt: skip
    return asset


async def assign(
    db: AsyncSession, tag_id: uuid.UUID, asset_id: uuid.UUID, actor: User, ip: str | None
) -> TagOut:
    tag = await get_tag(db, tag_id, lock=True)
    await _bind(db, tag, asset_id, actor, ip, "dashboard")
    return await _reload(db, tag.id)


async def fit(
    db: AsyncSession, token: str, asset_id: uuid.UUID, actor: User, ip: str | None
) -> TagOut:
    """Field staff fit a new tag (tapped, so it works) to a console registered without one."""
    tag = (
        await db.execute(
            select(NfcTag).where(NfcTag.token_hash == hash_token(token)).with_for_update()
        )
    ).scalar_one_or_none()
    if tag is None:
        await _unknown(db, actor, ip, "tag.resolve_unknown")
        raise NotFoundError(
            "This tag isn't recognised. Tell your administrator.", code="tag_not_found"
        )
    await _bind(db, tag, asset_id, actor, ip, "field")
    return await _reload(db, tag.id)


async def revoke(
    db: AsyncSession, tag_id: uuid.UUID, reason: str, actor: User, ip: str | None
) -> TagOut:
    tag = await get_tag(db, tag_id, lock=True)
    if tag.status == TagStatus.REVOKED:
        raise _invalid_state(tag, "UNASSIGNED or ACTIVE")
    before = tag.status.value
    tag.status = TagStatus.REVOKED
    tag.revoked_at = datetime.now(UTC)
    tag.revoke_reason = reason
    # asset_id is kept: the history shows which console the tag was on.
    audit.record(
        db,
        action="tag.revoked",
        entity_type="nfc_tag",
        entity_id=tag.id,
        actor_id=actor.id,
        ip=ip,
        before={"status": before},
        after={"status": "REVOKED", "reason": reason,
               "asset_id": str(tag.asset_id) if tag.asset_id else None},
    )  # fmt: skip
    await db.commit()
    logger.info(
        "tag revoked",
        extra={"tag_id": str(tag.id), "code": tag.code, "was": before, "actor_id": str(actor.id)},
    )
    return await _reload(db, tag.id)


async def replace(
    db: AsyncSession,
    old_id: uuid.UUID,
    new_id: uuid.UUID,
    reason: str,
    actor: User,
    ip: str | None,
) -> TagOut:
    """Move a console from its active tag to an unassigned one, atomically."""
    if old_id == new_id:
        raise ValidationFailedError(
            "Request validation failed",
            details=[{"field": "new_tag_id", "message": "Choose a different tag"}],
        )
    # Lock both rows in a fixed order so two concurrent replacements can't deadlock.
    locked = {}
    for tag_id in sorted((old_id, new_id), key=str):
        locked[tag_id] = await get_tag(db, tag_id, lock=True)
    old, new = locked[old_id], locked[new_id]
    if old.status != TagStatus.ACTIVE or old.asset_id is None:
        raise _invalid_state(old, "ACTIVE")
    if new.status != TagStatus.UNASSIGNED:
        raise _invalid_state(new, "UNASSIGNED")
    asset = await _bindable_asset(db, old.asset_id)
    now = datetime.now(UTC)

    old.status = TagStatus.REVOKED
    old.revoked_at = now
    old.revoke_reason = reason
    old.replaced_by_id = new.id
    await db.flush()  # free the console's "one active tag" slot before activating the new tag
    new.status = TagStatus.ACTIVE
    new.asset_id = asset.id
    new.assigned_by_id = actor.id
    new.assigned_at = now

    audit.record(
        db,
        action="tag.replaced",
        entity_type="nfc_tag",
        entity_id=old.id,
        actor_id=actor.id,
        ip=ip,
        before={"status": "ACTIVE"},
        after={"status": "REVOKED", "reason": reason, "replaced_by": new.code,
               "asset_id": str(asset.id)},
    )  # fmt: skip
    audit.record(
        db,
        action="tag.replaced",
        entity_type="nfc_tag",
        entity_id=new.id,
        actor_id=actor.id,
        ip=ip,
        before={"status": "UNASSIGNED"},
        after={"status": "ACTIVE", "replaces": old.code, "asset_id": str(asset.id),
               "serial": asset.serial_number},
    )  # fmt: skip
    await db.commit()
    logger.info(
        "tag replaced",
        extra={"old_code": old.code, "new_code": new.code, "asset_id": str(asset.id),
               "actor_id": str(actor.id)},
    )  # fmt: skip
    return await _reload(db, new.id)
