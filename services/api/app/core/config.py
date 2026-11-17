"""Application settings, loaded once from environment variables (prefix ``GEO_``).

Production safety checks live in ``_validate_for_environment`` so a misconfigured
deployment fails fast at startup instead of running insecurely.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_MIN_SECRET_LENGTH = 32


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GEO_", env_file=".env", extra="ignore")

    environment: Environment = Environment.LOCAL
    app_name: str = "Geo Tagging API"
    log_level: str = "INFO"

    # Database
    database_url: str = "postgresql+asyncpg://geo:geo_dev_password@127.0.0.1:5432/geo"
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_statement_timeout_ms: int = Field(default=10_000, ge=100)

    # Auth
    jwt_secret: SecretStr = SecretStr("local-dev-secret-change-me-0123456789abcdef")
    jwt_issuer: str = "geo-tagging"
    access_token_ttl_seconds: int = Field(default=15 * 60, ge=60)
    refresh_token_ttl_seconds: int = Field(default=30 * 24 * 3600, ge=3600)
    # "Keep me signed in" unticked: browser-session cookie, and the server also ends it after this.
    session_refresh_ttl_seconds: int = Field(default=12 * 3600, ge=300)
    # A rotated refresh token presented again within this window, while its replacement is still
    # unused, is treated as a retry (lost response on a flaky network, two tabs refreshing at
    # once) instead of theft. 0 disables the grace window.
    refresh_reuse_grace_seconds: int = Field(default=60, ge=0, le=300)
    refresh_cookie_name: str = "geo_refresh"
    refresh_cookie_secure: bool = True
    max_failed_logins: int = Field(default=5, ge=1)
    lockout_seconds: int = Field(default=15 * 60, ge=60)

    # HTTP
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://localhost:5174"]
    )
    trusted_proxy_hops: int = Field(default=1, ge=0, le=5)

    # NFC tags: the URL written to every physical tag is "{tag_base_url}/t/{token}". It cannot be
    # changed once tags are written, so production should use a dedicated, permanent tag domain
    # owned by the client (e.g. https://tag.<client-domain>) that can redirect if hosting moves.
    tag_base_url: str = "http://localhost:8081"

    # Object storage (any S3-compatible service: SeaweedFS locally/on-prem, cloud storage in
    # production). Browsers never talk to the storage host directly: with s3_same_origin the
    # pre-signed URLs are returned as same-origin paths ("/<bucket>/<key>?X-Amz-...") that the
    # gateway (and the Vite dev proxy) forwards to the storage endpoint, so the CSP stays
    # "connect-src 'self'" and the bucket needs no CORS rules.
    s3_endpoint_url: str | None = "http://127.0.0.1:8333"  # None = AWS S3 default endpoint
    s3_region: str = "us-east-1"
    s3_bucket: str = Field(default="geo-images", pattern=r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
    s3_access_key_id: SecretStr = SecretStr("local-dev-s3-key")
    s3_secret_access_key: SecretStr = SecretStr("local-dev-s3-secret-change-me-0123456789")
    s3_same_origin: bool = True
    upload_url_ttl_seconds: int = Field(default=300, ge=60, le=3600)
    download_url_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    # JSON request bodies (E14-2). Images never pass through the API (pre-signed uploads); the
    # largest body is the hospital import CSV (≤ 1 MB of text, a little more as JSON).
    max_request_bytes: int = Field(default=2 * 1024 * 1024, ge=64 * 1024, le=16 * 1024 * 1024)
    max_image_bytes: int = Field(default=8 * 1024 * 1024, ge=100_000, le=25 * 1024 * 1024)

    # Internal services
    vision_url: str = "http://127.0.0.1:8100"
    vision_shared_secret: SecretStr = SecretStr("local-dev-vision-secret-0123456789abcdef")

    # Alert notifications (E11-11). Each channel is off until configured. Links in emails point
    # at the admin dashboard.
    admin_base_url: str = "http://localhost:8080"
    # Background sender in the API process (seconds between outbox checks; 0 = off, use the
    # "send-notifications" command from a scheduler instead).
    notify_interval_seconds: int = Field(default=15, ge=0, le=3600)
    # Email via any SMTP server: the client's relay (Microsoft 365 / Google Workspace), a cloud
    # service (e.g. Amazon SES) or self-hosted. Locally: Mailpit (web inbox on :8025).
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_security: Literal["starttls", "tls", "none"] = "starttls"
    smtp_from: str = "Geo Tagging <alerts@localhost>"
    # SMS via the open-source "SMS Gateway for Android" (Apache-2.0): the full send URL of its
    # cloud, self-hosted or on-phone server, e.g. https://api.sms-gate.app/3rdparty/v1/messages.
    sms_gateway_url: str | None = None
    sms_gateway_username: str | None = None
    sms_gateway_password: SecretStr | None = None

    # Address lookup for the hospital import (E13-2): OpenStreetMap Nominatim, called only from the
    # server, at most once a second, results cached. Its usage policy asks for an identifying app
    # name with a contact: set GEO_GEOCODER_USER_AGENT to include the operator's email in production.
    # Empty URL = lookups off. The client can point this at their own Nominatim.
    geocoder_url: str = "https://nominatim.openstreetmap.org"
    geocoder_user_agent: str = "GeoTagging/1.0 (Translumania console registry)"

    @property
    def is_production_like(self) -> bool:
        return self.environment in (Environment.STAGING, Environment.PRODUCTION)

    @model_validator(mode="after")
    def _validate_for_environment(self) -> Settings:
        self.tag_base_url = self.tag_base_url.rstrip("/")
        self.admin_base_url = self.admin_base_url.rstrip("/")
        if self.is_production_like:
            problems = self._secret_problems() + self._address_problems()
            if problems:
                raise ValueError("; ".join(problems))
        return self

    def _secret_problems(self) -> list[str]:
        """No development default or short secret may reach staging/production (E14-3)."""
        problems = [
            f"GEO_{name.upper()} must be a random value of at least 32 characters"
            for name in ("jwt_secret", "vision_shared_secret", "s3_secret_access_key")
            if _weak(getattr(self, name).get_secret_value())
        ]
        if "geo_dev_password" in self.database_url:
            problems.append("GEO_DATABASE_URL must not use the development password")
        if "local-dev" in self.s3_access_key_id.get_secret_value():
            problems.append("GEO_S3_ACCESS_KEY_ID must be the real storage key")
        if not self.refresh_cookie_secure:
            problems.append("GEO_REFRESH_COOKIE_SECURE must be true outside local/test")
        return problems

    def _address_problems(self) -> list[str]:
        """Public addresses are https, origins explicit."""
        problems = []
        if self.smtp_host and self.smtp_security == "none":
            problems.append("GEO_SMTP_SECURITY must be starttls or tls (alert emails)")
        if self.sms_gateway_url and not self.sms_gateway_url.startswith("https://"):
            problems.append("GEO_SMS_GATEWAY_URL must use https://")
        if not self.tag_base_url.startswith("https://") or "localhost" in self.tag_base_url:
            problems.append("GEO_TAG_BASE_URL must be the public https:// tag domain")
        if not self.admin_base_url.startswith("https://"):
            problems.append("GEO_ADMIN_BASE_URL must be the public https:// dashboard address")
        if any(origin == "*" for origin in self.cors_origins):
            problems.append("GEO_CORS_ORIGINS must list explicit origins, not '*'")
        elif any(not origin.startswith("https://") for origin in self.cors_origins):
            problems.append("GEO_CORS_ORIGINS must be https:// origins")
        return problems


def _weak(value: str) -> bool:
    return len(value) < _MIN_SECRET_LENGTH or "change-me" in value or "local-dev" in value


@lru_cache
def get_settings() -> Settings:
    return Settings()
