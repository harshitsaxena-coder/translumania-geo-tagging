import csv
import os
import subprocess
import sys
from pathlib import Path

from httpx import AsyncClient
from sqlalchemy import func, select

from app.core import db
from app.models import AuditLog, Hospital

API_DIR = Path(__file__).resolve().parents[1]


def _run(*args: str, password: str) -> subprocess.CompletedProcess[str]:
    env = {"GEO_BOOTSTRAP_PASSWORD": password, "PATH": "/usr/bin:/bin"}
    env.update({k: v for k, v in os.environ.items() if k.startswith("GEO_")})
    return subprocess.run(  # noqa: S603 — fixed argv, test only
        [sys.executable, "-m", "app.cli", "create-admin", *args],
        cwd=API_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


async def test_create_admin_cli_bootstraps_a_working_admin(client: AsyncClient) -> None:
    result = _run("--email", "Ops@Example.com", "--name", "Ops Admin", password="Bootstrap-2026x")
    assert result.returncode == 0, result.stderr
    resp = await client.post(
        "/api/v1/auth/login", json={"email": "ops@example.com", "password": "Bootstrap-2026x"}
    )
    assert resp.status_code == 200
    assert resp.json()["user"]["role"] == "ADMIN"

    again = _run("--email", "ops@example.com", "--name", "Ops Admin", password="Bootstrap-2026x")
    assert again.returncode == 1


def test_create_admin_cli_rejects_weak_password() -> None:
    result = _run("--email", "weak@example.com", "--name", "Weak", password="short")
    assert result.returncode == 2
    assert "Invalid input" in result.stderr


def _seed(
    password: str, *args: str, environment: str | None = None
) -> subprocess.CompletedProcess[str]:
    env = {"GEO_DEMO_PASSWORD": password, "PATH": "/usr/bin:/bin"}
    env.update({k: v for k, v in os.environ.items() if k.startswith("GEO_")})
    if environment:
        env["GEO_ENVIRONMENT"] = environment
    return subprocess.run(  # noqa: S603 — fixed argv, test only
        [sys.executable, "-m", "app.cli", "seed-demo", *args],
        cwd=API_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


async def test_seed_demo_is_idempotent_and_accounts_work(client: AsyncClient) -> None:
    first = _seed("Demo-pass-2026", "--email-domain", "example.org")
    assert first.returncode == 0, first.stderr
    assert "5 hospitals and 5 users created" in first.stdout

    second = _seed("Demo-pass-2026", "--email-domain", "example.org")
    assert second.returncode == 0
    assert "0 hospitals and 0 users created" in second.stdout

    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "demo.engineer1@example.org", "password": "Demo-pass-2026"},
    )
    assert resp.status_code == 200
    assert resp.json()["user"]["role"] == "ENGINEER"

    async with db.get_sessionmaker()() as s:
        hospitals = (await s.execute(select(func.count()).select_from(Hospital))).scalar_one()
        audited = (
            await s.execute(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action.in_(["hospital.created", "user.created"]))
            )
        ).scalar_one()
    assert hospitals == 5
    assert audited == 10


def test_seed_demo_refuses_production_and_weak_passwords() -> None:
    weak = _seed("short")
    assert weak.returncode == 2 and "Invalid input" in weak.stderr
    prod = _seed("Demo-pass-2026", environment="production")
    # Production settings also refuse the default dev secrets, so either refusal is fine:
    # the important part is that nothing is seeded.
    assert prod.returncode != 0


def _create_tags(*args: str) -> subprocess.CompletedProcess[str]:
    env = {"PATH": "/usr/bin:/bin"}
    env.update({k: v for k, v in os.environ.items() if k.startswith("GEO_")})
    return subprocess.run(  # noqa: S603 — fixed argv, test only
        [sys.executable, "-m", "app.cli", "create-tags", *args],
        cwd=API_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


async def test_create_tags_cli_writes_private_csv(tmp_path: Path) -> None:
    out = tmp_path / "tags.csv"
    result = _create_tags("--count", "4", "--out", str(out))
    assert result.returncode == 0, result.stderr
    assert "TEST TAGS" in result.stdout  # not production: loud warning
    assert out.stat().st_mode & 0o777 == 0o600  # owner-only: holds the secret URLs

    rows = list(csv.reader(out.open()))
    assert rows[0] == ["code", "url"] and len(rows) == 5
    tokens = [url.rsplit("/", 1)[1] for _, url in rows[1:]]
    assert not any(token in result.stdout + result.stderr for token in tokens)

    async with db.get_sessionmaker()() as s:
        count = (
            await s.execute(
                select(func.count()).select_from(AuditLog).where(AuditLog.action == "tag.created")
            )
        ).scalar_one()
    assert count == 4

    again = _create_tags("--count", "1", "--out", str(out))  # never overwrites
    assert again.returncode == 1 and "already exists" in again.stderr


def test_create_tags_cli_validates_count(tmp_path: Path) -> None:
    result = _create_tags("--count", "0", "--out", str(tmp_path / "x.csv"))
    assert result.returncode == 2
    assert not (tmp_path / "x.csv").exists()


def _cli(*args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = {"PATH": "/usr/bin:/bin"}
    env.update({k: v for k, v in os.environ.items() if k.startswith("GEO_")})
    env.update(extra_env or {})
    return subprocess.run(  # noqa: S603 — fixed argv, test only
        [sys.executable, "-m", "app.cli", *args],
        cwd=API_DIR, env=env, capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip


def test_alert_commands_run() -> None:
    overdue = _cli("flag-overdue")
    assert overdue.returncode == 0, overdue.stderr
    assert "overdue-visit alert(s)" in overdue.stdout
    sent = _cli("send-notifications")
    assert sent.returncode == 0, sent.stderr
    assert "Notifications: 0 sent" in sent.stdout


def test_test_notification_explains_missing_settings() -> None:
    result = _cli("test-notification", "--email", "ops@example.com", "--phone", "+919800000000",
                  extra_env={"GEO_SMTP_HOST": "", "GEO_SMS_GATEWAY_URL": ""})  # fmt: skip
    assert result.returncode == 1
    assert "Email: not configured" in result.stdout and "SMS: not configured" in result.stdout
    assert _cli("test-notification").returncode == 2  # nothing to test


def test_test_notification_reports_delivery_failure() -> None:
    # Nothing listens on this port: the error is reported, never a stack trace.
    result = _cli("test-notification", "--email", "ops@example.com",
                  extra_env={"GEO_SMTP_HOST": "127.0.0.1", "GEO_SMTP_PORT": "1",
                             "GEO_SMTP_SECURITY": "none"})  # fmt: skip
    assert result.returncode == 1
    assert "Email: failed (SMTP:" in result.stdout
