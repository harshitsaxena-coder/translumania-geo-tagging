"""Test fixtures: a real PostgreSQL database (no mocks), migrated with Alembic once per run.

Configure with env vars (defaults match the local dev setup):
  GEO_TEST_DATABASE_URL   app connection (non-superuser)
  GEO_TEST_ADMIN_DSN      superuser DSN, used only to wipe tables between tests
"""

from __future__ import annotations

import io
import logging
import os
import uuid
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient

TEST_DB_URL = os.environ.get(
    "GEO_TEST_DATABASE_URL", "postgresql+asyncpg://geo:geo_dev_password@127.0.0.1:5432/geo_test"
)
ADMIN_DSN = os.environ.get("GEO_TEST_ADMIN_DSN", "postgresql://postgres@127.0.0.1:5432/geo_test")

os.environ.update(
    {
        "GEO_ENVIRONMENT": "test",
        "GEO_DATABASE_URL": TEST_DB_URL,
        "GEO_LOG_LEVEL": "WARNING",
        "GEO_CORS_ORIGINS": '["https://admin.test"]',
        # Local SeaweedFS from `make storage-up` (CI runs it as a service). Separate test bucket.
        "GEO_S3_ENDPOINT_URL": os.environ.get("GEO_TEST_S3_ENDPOINT", "http://127.0.0.1:8333"),
        "GEO_S3_BUCKET": "geo-images-test",
    }
)

from app.core import db  # noqa: E402 — env must be set before settings load
from app.core.config import get_settings  # noqa: E402
from app.core.logging import JsonFormatter  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import User  # noqa: E402
from app.models.enums import Role  # noqa: E402

PASSWORD = "Correct-horse-42"
ORIGIN = "https://admin.test"


@pytest.fixture(scope="session", autouse=True)
def _migrate() -> None:
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option(
        "script_location", os.path.join(os.path.dirname(__file__), "..", "migrations")
    )
    cfg.attributes["database_url"] = TEST_DB_URL
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session")
async def storage_ready() -> None:
    """Object storage is required like PostgreSQL is: fail loudly if it isn't running."""
    from app.core.storage import get_storage  # noqa: PLC0415 — after env is set

    storage = get_storage(get_settings())
    try:
        await storage.ensure_bucket()
    except Exception as exc:
        pytest.fail(f"Object storage not reachable ({exc}). Start it with `make storage-up`.")


@pytest.fixture(scope="session")
async def app():  # type: ignore[no-untyped-def]
    get_settings.cache_clear()
    application = create_app()
    db.init_engine(get_settings())
    yield application
    await db.dispose_engine()


@pytest.fixture(autouse=True)
async def _clean_db(app) -> AsyncIterator[None]:  # type: ignore[no-untyped-def]
    yield
    # Superuser + replica mode bypasses the audit_log immutability trigger for cleanup only.
    conn = await asyncpg.connect(ADMIN_DSN)
    try:
        await conn.execute("SET session_replication_role = replica")
        # DELETE (not TRUNCATE ... CASCADE) so seeded reference data like app_settings survives.
        for table in (
            "audit_log",
            "geocode_cache",
            "visit_images",
            "notifications",  # replica mode skips FK cascades, so delete before alerts
            "alerts",
            "visits",
            "nfc_tags",
            "assets",
            "hospitals",
            "refresh_tokens",
            "users",
        ):
            await conn.execute(f"DELETE FROM {table}")  # noqa: S608 — fixed table list
        await conn.execute("UPDATE app_settings SET updated_by_id = NULL")
    finally:
        await conn.close()


@pytest.fixture
async def client(app) -> AsyncIterator[AsyncClient]:  # type: ignore[no-untyped-def]
    # https base URL so Secure cookies are sent back, exactly like a browser would.
    transport = ASGITransport(app=app, client=("203.0.113.10", 50000))
    async with AsyncClient(
        transport=transport, base_url="https://api.test", headers={"Origin": ORIGIN}
    ) as c:
        yield c


@pytest.fixture
def captured_logs() -> Iterator[io.StringIO]:
    """Every log line (JSON, DEBUG and up, incl. SQL statements with parameters) emitted during
    the test, for asserting that secrets such as tag tokens never reach the logs."""
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    sql = logging.getLogger("sqlalchemy.engine")
    old_root, old_sql = root.level, sql.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    sql.setLevel(logging.INFO)  # SQL text + bound parameters
    try:
        yield buffer
    finally:
        root.removeHandler(handler)
        root.setLevel(old_root)
        sql.setLevel(old_sql)


@dataclass
class Account:
    user: User
    email: str
    password: str


@pytest.fixture
def make_user():  # type: ignore[no-untyped-def]
    async def _make(
        role: Role = Role.ENGINEER,
        *,
        active: bool = True,
        email: str | None = None,
        password: str = PASSWORD,
    ) -> Account:
        email = email or f"{role.value.lower()}-{uuid.uuid4().hex[:8]}@example.com"
        async with db.get_sessionmaker()() as session:
            user = User(
                email=email,
                full_name=f"Test {role.value.title()}",
                role=role,
                is_active=active,
                password_hash=await hash_password(password),
                password_changed_at=datetime.now(UTC).replace(microsecond=0),
            )
            session.add(user)
            await session.commit()
            return Account(user, email, password)

    return _make


async def login(client: AsyncClient, account: Account) -> str:
    resp = await client.post(
        "/api/v1/auth/login", json={"email": account.email, "password": account.password}
    )
    assert resp.status_code == 200, resp.text
    token: str = resp.json()["access_token"]
    return token


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
