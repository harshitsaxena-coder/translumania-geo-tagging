"""Auth endpoints.

The access token is returned in the body (kept in memory by the SPA). The refresh token is
set as an httpOnly, Secure, SameSite=Strict cookie scoped to the auth path, so page scripts
can never read it. Cookie-authenticated endpoints also verify the Origin header (CSRF
defence in depth).
"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app.core.config import Settings
from app.core.deps import CurrentUser, SessionDep, SettingsDep
from app.core.errors import PermissionDeniedError
from app.core.request_info import client_ip, user_agent
from app.modules.auth import service
from app.modules.auth.schemas import LoginRequest, TokenResponse
from app.modules.users.schemas import PasswordChange, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])

_COOKIE_PATH = "/api/v1/auth"


def _client(request: Request) -> service.ClientInfo:
    return service.ClientInfo(ip=client_ip(request), user_agent=user_agent(request))


def _check_origin(request: Request, settings: Settings) -> None:
    origin = request.headers.get("origin")
    if origin is not None and origin not in settings.cors_origins:
        raise PermissionDeniedError("Origin not allowed", code="bad_origin")


def _token_response(
    response: Response, settings: Settings, session: service.Session
) -> TokenResponse:
    response.set_cookie(
        settings.refresh_cookie_name,
        session.refresh_token,
        # No max_age = browser-session cookie when the user didn't choose "keep me signed in".
        max_age=settings.refresh_token_ttl_seconds if session.persistent else None,
        path=_COOKIE_PATH,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite="strict",
    )
    return TokenResponse(
        access_token=session.access_token,
        expires_in=settings.access_token_ttl_seconds,
        user=UserOut.model_validate(session.user),
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest, request: Request, response: Response, db: SessionDep, settings: SettingsDep
) -> TokenResponse:
    _check_origin(request, settings)
    session = await service.login(
        db, settings, body.email, body.password, _client(request), remember=body.remember
    )
    return _token_response(response, settings, session)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    request: Request, response: Response, db: SessionDep, settings: SettingsDep
) -> TokenResponse:
    _check_origin(request, settings)
    token = request.cookies.get(settings.refresh_cookie_name)
    session = await service.refresh(db, settings, token, _client(request))
    return _token_response(response, settings, session)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request, response: Response, db: SessionDep, settings: SettingsDep
) -> None:
    _check_origin(request, settings)
    await service.logout(db, request.cookies.get(settings.refresh_cookie_name), client_ip(request))
    response.delete_cookie(
        settings.refresh_cookie_name,
        path=_COOKIE_PATH,
        secure=settings.refresh_cookie_secure,
        httponly=True,
        samesite="strict",
    )


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/change-password", response_model=TokenResponse)
async def change_password(
    body: PasswordChange,
    request: Request,
    response: Response,
    user: CurrentUser,
    db: SessionDep,
    settings: SettingsDep,
) -> TokenResponse:
    session = await service.change_password(
        db,
        settings,
        user,
        body.current_password,
        body.new_password,
        _client(request),
        current_refresh=request.cookies.get(settings.refresh_cookie_name),
    )
    return _token_response(response, settings, session)
