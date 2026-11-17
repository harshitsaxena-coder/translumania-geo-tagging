import asyncpg
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from tests.conftest import TEST_DB_URL


async def test_audit_log_is_append_only_for_app_role() -> None:
    conn = await asyncpg.connect(TEST_DB_URL.replace("+asyncpg", ""))
    try:
        await conn.execute("INSERT INTO audit_log(action, entity_type) VALUES ('t', 'x')")
        for stmt in ("UPDATE audit_log SET action = 'y'", "DELETE FROM audit_log"):
            with pytest.raises(asyncpg.RaiseError, match="append-only"):
                await conn.execute(stmt)
    finally:
        await conn.close()


async def test_default_settings_are_seeded() -> None:
    conn = await asyncpg.connect(TEST_DB_URL.replace("+asyncpg", ""))
    try:
        radius = await conn.fetchval(
            "SELECT value->>'default_radius_m' FROM app_settings WHERE key='geofence'"
        )
    finally:
        await conn.close()
    assert radius == "100"


def test_production_rejects_insecure_defaults() -> None:
    # The development database URL is passed explicitly: the test run's own GEO_DATABASE_URL
    # differs between machines (CI uses another password).
    dev_database = Settings.model_fields["database_url"].default
    with pytest.raises(ValidationError) as exc:
        Settings(environment="production", cors_origins=["*"], database_url=dev_database)
    message = str(exc.value)
    assert "GEO_JWT_SECRET" in message and "GEO_CORS_ORIGINS" in message
    assert "GEO_TAG_BASE_URL" in message  # localhost default is refused
    assert "GEO_S3_SECRET_ACCESS_KEY" in message
    for name in ("GEO_ADMIN_BASE_URL", "GEO_DATABASE_URL", "GEO_S3_ACCESS_KEY_ID"):
        assert name in message  # development defaults are refused (E14-3)


STRONG = {
    "jwt_secret": "k" * 48,
    "vision_shared_secret": "v" * 48,
    "s3_secret_access_key": "s" * 48,
    "s3_access_key_id": "AKIAEXAMPLE",
    "database_url": "postgresql+asyncpg://geo_app:" + "p" * 32 + "@db:5432/geo",
    "admin_base_url": "https://admin.example.com",
    "cors_origins": ["https://admin.example.com"],
    "tag_base_url": "https://tag.example.com/",
}


def test_production_refuses_plain_http_origins() -> None:
    with pytest.raises(ValidationError, match="must be https:// origins"):
        Settings(
            environment="production", **{**STRONG, "cors_origins": ["http://admin.example.com"]}
        )


def test_production_accepts_strong_config() -> None:
    settings = Settings(environment="production", **STRONG)
    assert settings.is_production_like
    assert settings.tag_base_url == "https://tag.example.com"  # trailing slash removed


def test_production_rejects_plain_http_tag_domain() -> None:
    with pytest.raises(ValidationError, match="GEO_TAG_BASE_URL"):
        Settings(environment="production", **{**STRONG, "tag_base_url": "http://tag.example.com"})
