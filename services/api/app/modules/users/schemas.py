"""User request/response schemas and the password policy."""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, EmailStr, Field, field_validator, model_validator

from app.core.schemas import ApiModel
from app.models.enums import Role

PASSWORD_MIN = 10
PASSWORD_MAX = 128  # bounded so a huge password can't be used to burn CPU in Argon2
_MOBILE = re.compile(r"^\+?[0-9]{10,15}$")


# OWASP ASVS 5.0 (6.2.x): any characters are allowed (no "must contain a digit" rules); instead,
# passwords that are common, trivially simple or about this system are refused.
_COMMON_FILE = Path(__file__).resolve().parents[2] / "core" / "common_passwords.sha256"
_COMMON = frozenset(
    line.strip() for line in _COMMON_FILE.read_text().splitlines() if line and line[0] != "#"
)
_CONTEXT_WORDS = ("translumania", "geotagging", "geo tagging", "password")


def _check_password(value: str) -> str:
    lowered = value.lower()
    if len(set(value)) < 4:
        raise ValueError("Password is too simple")
    if hashlib.sha256(lowered.encode()).hexdigest() in _COMMON:
        raise ValueError("This password is too common; choose another")
    if any(word in lowered for word in _CONTEXT_WORDS):
        raise ValueError("Password must not contain the company, product or the word 'password'")
    return value


def _check_mobile(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = re.sub(r"[\s-]", "", value)
    if not _MOBILE.match(normalized):
        raise ValueError("Mobile number must be 10-15 digits, optionally starting with +")
    return normalized


EMAIL_NAME_IN_PASSWORD = "Password must not contain the email name"  # noqa: S105 — a message


def password_contains_email_name(email: str, password: str) -> bool:
    """Shared by create, admin reset and self-service change so the policy is identical."""
    return email.split("@", maxsplit=1)[0].lower() in password.lower()


Password = Annotated[
    str, Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX), AfterValidator(_check_password)
]
Mobile = Annotated[str | None, Field(default=None, max_length=20), AfterValidator(_check_mobile)]
Name = Annotated[str, Field(min_length=2, max_length=120)]
Region = Annotated[str | None, Field(default=None, max_length=60)]


class UserOut(ApiModel):
    id: uuid.UUID
    email: str
    full_name: str
    mobile: str | None
    role: Role
    region: str | None
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime


class UserCreate(ApiModel):
    email: EmailStr
    full_name: Name
    mobile: Mobile = None
    role: Role
    region: Region = None
    password: Password

    @model_validator(mode="after")
    def _password_not_email(self) -> UserCreate:
        if password_contains_email_name(self.email, self.password):
            raise ValueError(EMAIL_NAME_IN_PASSWORD)
        return self


class UserUpdate(ApiModel):
    """Partial update: omit a field to leave it unchanged. ``mobile``/``region`` may be cleared
    with null; the other fields are required columns, so an explicit null is rejected (422)."""

    full_name: Name | None = None
    mobile: Mobile = None
    role: Role | None = None
    region: Region = None
    is_active: bool | None = None

    @field_validator("full_name", "role", "is_active")
    @classmethod
    def _not_null(cls, value: object) -> object:
        # Runs only for values actually sent, so omitted fields still default to "unchanged".
        if value is None:
            raise ValueError("This field cannot be null; omit it to leave it unchanged")
        return value


class PasswordReset(ApiModel):
    new_password: Password


class PasswordChange(ApiModel):
    current_password: str = Field(min_length=1, max_length=PASSWORD_MAX)
    new_password: Password
