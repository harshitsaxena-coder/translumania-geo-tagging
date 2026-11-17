"""Password hashing, JWT access tokens and opaque refresh tokens.

* Passwords: Argon2id (argon2-cffi defaults, ~50 ms). Hashing runs in a worker thread so it
  never blocks the event loop.
* Access tokens: short-lived HS256 JWTs carrying user id, role and a password version, so a
  password change invalidates outstanding access tokens.
* Refresh tokens: 256-bit random strings; only their SHA-256 hash is stored.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import jwt
from anyio import to_thread
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings
from app.models.enums import Role

_hasher = PasswordHasher()
_ALGORITHM = "HS256"


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    # Used when the email is unknown so the response time doesn't reveal which emails exist.
    return _hasher.hash(secrets.token_urlsafe(16))


async def hash_password(password: str) -> str:
    return await to_thread.run_sync(_hasher.hash, password)


async def verify_password(password_hash: str | None, password: str) -> bool:
    target = password_hash or _dummy_hash()

    def _verify() -> bool:
        try:
            return _hasher.verify(target, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    ok = await to_thread.run_sync(_verify)
    return ok and password_hash is not None


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def password_version(changed_at: datetime) -> int:
    return int(changed_at.timestamp())


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: uuid.UUID
    role: Role
    password_version: int


def create_access_token(settings: Settings, user_id: uuid.UUID, role: Role, pwv: int) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "role": role.value,
        "pwv": pwv,
        "typ": "access",
        "iss": settings.jwt_issuer,
        "iat": now,
        "exp": now + timedelta(seconds=settings.access_token_ttl_seconds),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm=_ALGORITHM)


def decode_access_token(settings: Settings, token: str) -> AccessClaims | None:
    """Return claims for a valid access token, or ``None`` for anything invalid/expired."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[_ALGORITHM],  # pinned: never accept "none" or asymmetric confusion
            issuer=settings.jwt_issuer,
            options={"require": ["sub", "exp", "iat", "iss", "typ", "role", "pwv"]},
        )
        if payload["typ"] != "access":
            return None
        return AccessClaims(uuid.UUID(payload["sub"]), Role(payload["role"]), int(payload["pwv"]))
    except (jwt.PyJWTError, ValueError, KeyError):
        return None


def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


_UPLOAD_AUDIENCE = "geo-upload"


@dataclass(frozen=True, slots=True)
class UploadTicket:
    """Signed proof that the API issued an upload slot: who, which key, what type and size."""

    user_id: uuid.UUID
    key: str
    content_type: str
    size_bytes: int
    kind: str


def create_upload_ticket(settings: Settings, ticket: UploadTicket, ttl_seconds: int) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(ticket.user_id),
        "key": ticket.key,
        "ct": ticket.content_type,
        "size": ticket.size_bytes,
        "kind": ticket.kind,
        "typ": "upload",
        "aud": _UPLOAD_AUDIENCE,
        "iss": settings.jwt_issuer,
        "iat": now,
        # Upload must start within the URL's lifetime; completing it may take a little longer
        # on a weak network.
        "exp": now + timedelta(seconds=ttl_seconds * 2),
    }
    return jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm=_ALGORITHM)


def decode_upload_ticket(settings: Settings, token: str) -> UploadTicket | None:
    try:
        p = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[_ALGORITHM],
            audience=_UPLOAD_AUDIENCE,
            issuer=settings.jwt_issuer,
            options={"require": ["sub", "exp", "key", "ct", "size", "kind", "typ", "aud"]},
        )
        if p["typ"] != "upload":
            return None
        return UploadTicket(uuid.UUID(p["sub"]), p["key"], p["ct"], int(p["size"]), p["kind"])
    except (jwt.PyJWTError, ValueError, KeyError, TypeError):
        return None


TAG_TOKEN_BYTES = 16  # 128 bits -> 22 URL-safe characters; short enough for an NTAG213 URL


def new_tag_token() -> str:
    """Random token for an NFC tag URL. Store only ``hash_token(token)``."""
    return secrets.token_urlsafe(TAG_TOKEN_BYTES)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())
