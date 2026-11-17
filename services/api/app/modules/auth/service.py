"""Login, refresh-token rotation, logout and password change.

Transactions: the session auto-begins on first use; each service function ends with an
explicit ``commit()``. Where a failure must still be persisted (failed-login counter, token
reuse revocation) we commit first and raise afterwards.

Refresh rotation and the grace window
-------------------------------------
Every refresh revokes the presented token and links it to its replacement
(``replaced_by_id``). Presenting a revoked token again normally means it was stolen, so the
whole family is revoked. One exception: if it comes back within
``refresh_reuse_grace_seconds`` of its rotation *and its replacement has never been used*,
the client most likely never received the previous response (phone on a weak network, or two
tabs refreshing at the same moment). Then the unused replacement is revoked and a fresh token
is issued, so field staff are not signed out by a dropped packet. Once the replacement has
been used, or the window has passed, the reuse rule applies as before.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AuthenticationError, ValidationFailedError
from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    new_opaque_token,
    password_needs_rehash,
    password_version,
    verify_password,
)
from app.models import RefreshToken, User
from app.modules.audit import service as audit
from app.modules.users.schemas import EMAIL_NAME_IN_PASSWORD, password_contains_email_name

logger = get_logger("auth")


@dataclass(frozen=True, slots=True)
class ClientInfo:
    ip: str | None
    user_agent: str | None


@dataclass(frozen=True, slots=True)
class Session:
    user: User
    access_token: str
    refresh_token: str
    persistent: bool


def _now() -> datetime:
    return datetime.now(UTC)


def _invalid_credentials(settings: Settings) -> AuthenticationError:
    # One message for unknown email, wrong password and locked account, so responses never
    # reveal which accounts exist or are locked; it still tells a real user about the lockout.
    minutes = max(1, settings.lockout_seconds // 60)
    return AuthenticationError(
        f"Invalid email or password. After {settings.max_failed_logins} failed attempts the "
        f"account is locked for {minutes} minutes.",
        code="invalid_credentials",
    )


def _session_expired() -> AuthenticationError:
    return AuthenticationError("Session expired, please sign in again", code="invalid_token")


async def login(
    db: AsyncSession,
    settings: Settings,
    email: str,
    password: str,
    client: ClientInfo,
    *,
    remember: bool = True,
) -> Session:
    # Row lock serialises concurrent attempts on one account so the failure counter can't race.
    user = (
        await db.execute(
            select(User).where(func.lower(User.email) == email.lower()).with_for_update()
        )
    ).scalar_one_or_none()

    # Always run the hash check (a dummy hash for unknown emails) so timing is uniform, including
    # for locked accounts.
    valid = await verify_password(user.password_hash if user else None, password)

    if user is None:
        await db.rollback()
        logger.info("login failed: unknown email")
        raise _invalid_credentials(settings)

    if user.locked_until and user.locked_until > _now():
        logger.warning("login blocked: account locked", extra={"user_id": str(user.id)})
        await db.rollback()  # rollback expires loaded objects, so log first
        raise _invalid_credentials(settings)

    if not valid:
        _register_failure(db, user, settings, client)
        await db.commit()
        raise _invalid_credentials(settings)

    if not user.is_active:
        logger.info("login refused: inactive account", extra={"user_id": str(user.id)})
        await db.rollback()
        raise _invalid_credentials(settings)

    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = _now()
    if password_needs_rehash(user.password_hash):
        user.password_hash = await hash_password(password)
    refresh_token, _ = await _issue_refresh(
        db, settings, user.id, uuid.uuid4(), client, persistent=remember
    )
    audit.record(
        db,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        actor_id=user.id,
        ip=client.ip,
        after={"remember": remember},
    )
    await db.commit()

    logger.info(
        "login succeeded",
        extra={"user_id": str(user.id), "role": user.role.value, "remember": remember},
    )
    return Session(user, _access_for(settings, user), refresh_token, remember)


def _register_failure(db: AsyncSession, user: User, settings: Settings, client: ClientInfo) -> None:
    user.failed_login_count += 1
    locked = user.failed_login_count >= settings.max_failed_logins
    if locked:
        user.locked_until = _now() + timedelta(seconds=settings.lockout_seconds)
        user.failed_login_count = 0
    audit.record(
        db,
        action="auth.login_failed",
        entity_type="user",
        entity_id=user.id,
        actor_id=None,
        ip=client.ip,
        after={"locked": locked},
    )
    logger.info("login failed: wrong password", extra={"user_id": str(user.id), "locked": locked})


async def refresh(
    db: AsyncSession, settings: Settings, token: str | None, client: ClientInfo
) -> Session:
    if not token:
        raise _session_expired()

    row = (
        await db.execute(
            select(RefreshToken)
            .where(RefreshToken.token_hash == hash_token(token))
            .with_for_update()
        )
    ).scalar_one_or_none()

    if row is None or row.expires_at <= _now():
        await db.rollback()
        raise _session_expired()

    if row.revoked_at is not None:
        if await _is_retry_within_grace(db, settings, row):
            return await _retry_rotation(db, settings, row, client)
        # A rotated token was presented again: assume it was stolen and end every session
        # descended from the same login.
        await _revoke_family(db, row.family_id)
        audit.record(
            db,
            action="auth.refresh_reuse",
            entity_type="user",
            entity_id=row.user_id,
            actor_id=None,
            ip=client.ip,
        )
        await db.commit()
        logger.warning(
            "refresh token reuse detected; family revoked", extra={"user_id": str(row.user_id)}
        )
        raise _session_expired()

    user = await _active_user(db, row.user_id)
    now = _now()
    row.revoked_at = now
    new_refresh, new_row = await _issue_refresh(
        db, settings, user.id, row.family_id, client, persistent=row.persistent
    )
    row.replaced_by_id = new_row.id
    await db.commit()
    return Session(user, _access_for(settings, user), new_refresh, row.persistent)


async def _is_retry_within_grace(db: AsyncSession, settings: Settings, row: RefreshToken) -> bool:
    if settings.refresh_reuse_grace_seconds == 0 or row.replaced_by_id is None:
        return False  # disabled, or revoked by logout/password change rather than rotation
    if row.revoked_at is None or row.revoked_at <= _now() - timedelta(
        seconds=settings.refresh_reuse_grace_seconds
    ):
        return False
    successor = (
        await db.execute(
            select(RefreshToken).where(RefreshToken.id == row.replaced_by_id).with_for_update()
        )
    ).scalar_one_or_none()
    return successor is not None and successor.revoked_at is None


async def _retry_rotation(
    db: AsyncSession, settings: Settings, row: RefreshToken, client: ClientInfo
) -> Session:
    user = await _active_user(db, row.user_id)
    # The unused replacement is retired and the retried token now points at the new one, so a
    # second retry inside the window works too. revoked_at is left as is: the window is
    # measured from the original rotation and cannot be extended by retrying.
    await db.execute(
        update(RefreshToken).where(RefreshToken.id == row.replaced_by_id).values(revoked_at=_now())
    )
    new_refresh, new_row = await _issue_refresh(
        db, settings, user.id, row.family_id, client, persistent=row.persistent
    )
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.id == row.replaced_by_id)
        .values(replaced_by_id=new_row.id)
    )
    row.replaced_by_id = new_row.id
    audit.record(
        db,
        action="auth.refresh_retry",
        entity_type="user",
        entity_id=user.id,
        actor_id=user.id,
        ip=client.ip,
    )
    await db.commit()
    logger.info("refresh retried within grace window", extra={"user_id": str(user.id)})
    return Session(user, _access_for(settings, user), new_refresh, row.persistent)


async def _active_user(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        await db.rollback()
        raise AuthenticationError("Account is not active", code="invalid_token")
    return user


async def logout(db: AsyncSession, token: str | None, actor_ip: str | None) -> None:
    if not token:
        return
    row = (
        await db.execute(select(RefreshToken).where(RefreshToken.token_hash == hash_token(token)))
    ).scalar_one_or_none()
    if row is None:
        await db.rollback()
        return
    await _revoke_family(db, row.family_id)
    audit.record(
        db,
        action="auth.logout",
        entity_type="user",
        entity_id=row.user_id,
        actor_id=row.user_id,
        ip=actor_ip,
    )
    await db.commit()
    logger.info("logout", extra={"user_id": str(row.user_id)})


async def change_password(
    db: AsyncSession,
    settings: Settings,
    user: User,
    current: str,
    new: str,
    client: ClientInfo,
    *,
    current_refresh: str | None = None,
) -> Session:
    if not await verify_password(user.password_hash, current):
        raise AuthenticationError("Current password is incorrect", code="invalid_credentials")
    if current == new:
        raise AuthenticationError(
            "New password must differ from the current one",
            code="password_unchanged",
            status_code=400,
        )
    if password_contains_email_name(user.email, new):
        raise ValidationFailedError(
            "Request validation failed",
            details=[{"field": "new_password", "message": EMAIL_NAME_IN_PASSWORD}],
        )
    # Keep the device's "keep me signed in" choice for the new session.
    persistent = True
    if current_refresh:
        persistent = (
            await db.execute(
                select(RefreshToken.persistent).where(
                    RefreshToken.token_hash == hash_token(current_refresh),
                    RefreshToken.user_id == user.id,
                )
            )
        ).scalar_one_or_none() is not False
    user.password_hash = await hash_password(new)
    user.password_changed_at = _now()
    await revoke_all_for_user(db, user.id)
    refresh_token, _ = await _issue_refresh(
        db, settings, user.id, uuid.uuid4(), client, persistent=persistent
    )
    audit.record(
        db,
        action="auth.password_changed",
        entity_type="user",
        entity_id=user.id,
        actor_id=user.id,
        ip=client.ip,
    )
    await db.commit()
    logger.info("password changed", extra={"user_id": str(user.id)})
    return Session(user, _access_for(settings, user), refresh_token, persistent)


async def revoke_all_for_user(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


async def _revoke_family(db: AsyncSession, family_id: uuid.UUID) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


async def _issue_refresh(
    db: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    family_id: uuid.UUID,
    client: ClientInfo,
    *,
    persistent: bool,
) -> tuple[str, RefreshToken]:
    token = new_opaque_token()
    ttl = settings.refresh_token_ttl_seconds if persistent else settings.session_refresh_ttl_seconds
    row = RefreshToken(
        user_id=user_id,
        family_id=family_id,
        token_hash=hash_token(token),
        expires_at=_now() + timedelta(seconds=ttl),
        user_agent=client.user_agent,
        ip=client.ip,
        persistent=persistent,
    )
    db.add(row)
    await db.flush()  # assigns row.id before another row references it
    return token, row


def _access_for(settings: Settings, user: User) -> str:
    return create_access_token(
        settings, user.id, user.role, password_version(user.password_changed_at)
    )
