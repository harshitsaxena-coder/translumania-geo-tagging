"""Shared FastAPI dependencies: settings, DB session, current user and role checks."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.core.errors import AuthenticationError, PermissionDeniedError
from app.core.geocode import Geocoder, get_geocoder
from app.core.security import decode_access_token, password_version
from app.core.storage import Storage, get_storage
from app.core.vision import VisionClient, get_vision
from app.models import User
from app.models.enums import Role

SettingsDep = Annotated[Settings, Depends(get_settings)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]

_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    session: SessionDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Authentication required")
    claims = decode_access_token(settings, credentials.credentials)
    if claims is None:
        raise AuthenticationError("Invalid or expired token", code="invalid_token")
    # One primary-key lookup per request: lets deactivation and password changes take effect
    # immediately instead of waiting for the access token to expire.
    user = await session.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("Account is not active", code="invalid_token")
    if password_version(user.password_changed_at) != claims.password_version:
        raise AuthenticationError("Session expired, please sign in again", code="invalid_token")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: Role) -> Callable[..., Coroutine[Any, Any, User]]:
    allowed = frozenset(roles)

    async def _check(user: CurrentUser) -> User:
        if user.role not in allowed:
            raise PermissionDeniedError("You do not have permission to perform this action")
        return user

    return _check


AdminUser = Annotated[User, Depends(require_roles(Role.ADMIN))]


def _storage(settings: SettingsDep) -> Storage:
    return get_storage(settings)


StorageDep = Annotated[Storage, Depends(_storage)]

# Sales register consoles, engineers verify them: the roles that take photos in the field.
FieldUser = Annotated[User, Depends(require_roles(Role.SALES, Role.ENGINEER))]


def _vision(settings: SettingsDep) -> VisionClient:
    return get_vision(settings)


VisionDep = Annotated[VisionClient, Depends(_vision)]


def _geocoder(settings: SettingsDep) -> Geocoder:
    return get_geocoder(settings)


GeocoderDep = Annotated[Geocoder, Depends(_geocoder)]
