"""User administration (admin only)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ConflictError, NotFoundError, ValidationFailedError
from app.core.logging import get_logger
from app.core.schemas import Page, PageParams
from app.core.security import hash_password
from app.models import User
from app.models.enums import Role
from app.modules.audit import service as audit
from app.modules.auth.service import revoke_all_for_user
from app.modules.users.schemas import (
    EMAIL_NAME_IN_PASSWORD,
    UserCreate,
    UserOut,
    UserUpdate,
    password_contains_email_name,
)

logger = get_logger("users")

_AUDITED_FIELDS = ("email", "full_name", "mobile", "role", "region", "is_active")


def _snapshot(user: User) -> dict[str, Any]:
    return {f: (v.value if isinstance(v := getattr(user, f), Role) else v) for f in _AUDITED_FIELDS}


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def list_users(
    db: AsyncSession, page: PageParams, q: str | None, role: Role | None, active: bool | None
) -> Page[UserOut]:
    filters = []
    if q:
        pattern = f"%{_escape_like(q.strip().lower())}%"
        filters.append(
            or_(
                func.lower(User.email).like(pattern, escape="\\"),
                func.lower(User.full_name).like(pattern, escape="\\"),
            )
        )
    if role is not None:
        filters.append(User.role == role)
    if active is not None:
        filters.append(User.is_active.is_(active))

    total = (await db.execute(select(func.count()).select_from(User).where(*filters))).scalar_one()
    rows = (
        (
            await db.execute(
                select(User)
                .where(*filters)
                .order_by(User.full_name, User.id)
                .limit(page.limit)
                .offset(page.offset)
            )
        )
        .scalars()
        .all()
    )
    return Page(
        items=[UserOut.model_validate(u) for u in rows],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


async def get_user(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise NotFoundError("User not found")
    return user


async def create_user(db: AsyncSession, data: UserCreate, actor: User, ip: str | None) -> User:
    user = User(
        email=data.email.lower(),
        full_name=data.full_name,
        mobile=data.mobile,
        role=data.role,
        region=data.region,
        password_hash=await hash_password(data.password),
        password_changed_at=datetime.now(UTC),
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError("A user with this email already exists", code="email_taken") from exc
    audit.record(
        db,
        action="user.created",
        entity_type="user",
        entity_id=user.id,
        actor_id=actor.id,
        ip=ip,
        after=_snapshot(user),
    )
    await db.commit()
    logger.info(
        "user created",
        extra={"user_id": str(user.id), "role": user.role.value, "actor_id": str(actor.id)},
    )
    return user


async def update_user(
    db: AsyncSession, user_id: uuid.UUID, data: UserUpdate, actor: User, ip: str | None
) -> User:
    user = await get_user(db, user_id)
    changes = data.model_dump(exclude_unset=True)
    if user.id == actor.id and (
        changes.get("is_active") is False or ("role" in changes and changes["role"] != Role.ADMIN)
    ):
        # Prevents an admin locking themselves (and possibly everyone) out.
        raise AppError("You cannot deactivate or demote your own account", code="self_modification")

    before = _snapshot(user)
    for field, value in changes.items():
        setattr(user, field, value)
    if changes.get("is_active") is False:
        await revoke_all_for_user(db, user.id)

    old, new = audit.diff(before, _snapshot(user))
    if new:
        audit.record(
            db,
            action="user.updated",
            entity_type="user",
            entity_id=user.id,
            actor_id=actor.id,
            ip=ip,
            before=old,
            after=new,
        )
    await db.commit()
    logger.info(
        "user updated",
        extra={"user_id": str(user.id), "fields": sorted(new), "actor_id": str(actor.id)},
    )
    return user


async def reset_password(
    db: AsyncSession, user_id: uuid.UUID, new_password: str, actor: User, ip: str | None
) -> None:
    user = await get_user(db, user_id)
    if password_contains_email_name(user.email, new_password):
        raise ValidationFailedError(
            "Request validation failed",
            details=[{"field": "new_password", "message": EMAIL_NAME_IN_PASSWORD}],
        )
    user.password_hash = await hash_password(new_password)
    user.password_changed_at = datetime.now(UTC)
    user.failed_login_count = 0
    user.locked_until = None
    await revoke_all_for_user(db, user.id)
    audit.record(
        db,
        action="user.password_reset",
        entity_type="user",
        entity_id=user.id,
        actor_id=actor.id,
        ip=ip,
    )
    await db.commit()
    logger.info(
        "password reset by admin", extra={"user_id": str(user.id), "actor_id": str(actor.id)}
    )
