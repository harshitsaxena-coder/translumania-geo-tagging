from __future__ import annotations

from typing import Literal

from pydantic import EmailStr, Field

from app.core.schemas import ApiModel
from app.modules.users.schemas import PASSWORD_MAX, UserOut


class LoginRequest(ApiModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=PASSWORD_MAX)
    # "Keep me signed in on this device". False: the refresh cookie lasts only for the browser
    # session and the server ends it after GEO_SESSION_REFRESH_TTL_SECONDS.
    remember: bool = True


class TokenResponse(ApiModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 — OAuth2 token type, not a secret
    expires_in: int
    user: UserOut
