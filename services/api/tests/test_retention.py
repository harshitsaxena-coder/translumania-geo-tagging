"""Retention (E14-6): old alert messages and long-expired sessions are deleted; records are kept."""

import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from httpx import AsyncClient
from sqlalchemy import delete, select

from app.core import db
from app.models import Alert, AppSetting, AuditLog, Notification, RefreshToken
from app.models.enums import (
    AlertSeverity,
    AlertType,
    NotificationChannel,
    NotificationStatus,
    Role,
)
from app.modules.retention.service import purge_expired
from tests.conftest import bearer, login

NOW = datetime.now(UTC)


async def _alert() -> uuid.UUID:
    async with db.get_sessionmaker()() as s:
        alert = Alert(type=AlertType.LOCATION_MISMATCH, severity=AlertSeverity.EXCEPTION,
                      title="Location mismatch", message="Far away")  # fmt: skip
        s.add(alert)
        await s.commit()
        return alert.id


async def _message(alert_id: uuid.UUID, status: NotificationStatus, days_old: int) -> uuid.UUID:
    async with db.get_sessionmaker()() as s:
        note = Notification(
            alert_id=alert_id, channel=NotificationChannel.EMAIL, recipient="admin@example.com",
            subject="[Geo Tagging] Exception", body="…", status=status,
            created_at=NOW - timedelta(days=days_old),
        )  # fmt: skip
        s.add(note)
        await s.commit()
        return note.id


async def _session(user_id: uuid.UUID, expired_days_ago: int) -> uuid.UUID:
    async with db.get_sessionmaker()() as s:
        token = RefreshToken(
            user_id=user_id, family_id=uuid.uuid4(), token_hash=uuid.uuid4().hex * 2,
            expires_at=NOW - timedelta(days=expired_days_ago),
        )  # fmt: skip
        s.add(token)
        await s.commit()
        return token.id


async def _remaining() -> tuple[set[uuid.UUID], set[uuid.UUID]]:
    async with db.get_sessionmaker()() as s:
        notes = set((await s.execute(select(Notification.id))).scalars())
        tokens = set((await s.execute(select(RefreshToken.id))).scalars())
        return notes, tokens


async def test_purge_deletes_only_what_is_past_its_period(make_user) -> None:  # type: ignore[no-untyped-def]
    alert = await _alert()
    old_sent = await _message(alert, NotificationStatus.SENT, 91)
    old_failed = await _message(alert, NotificationStatus.FAILED, 120)
    old_pending = await _message(alert, NotificationStatus.PENDING, 200)  # never deleted
    recent = await _message(alert, NotificationStatus.SENT, 10)
    user = (await make_user(Role.ENGINEER)).user
    long_expired = await _session(user.id, 31)
    just_expired = await _session(user.id, 2)
    active = await _session(user.id, -10)  # expires in 10 days

    async with db.get_sessionmaker()() as s:
        counts = await purge_expired(s, NOW)
    assert counts == {"notifications": 2, "sessions": 1}
    notes, tokens = await _remaining()
    assert notes == {old_pending, recent} and not {old_sent, old_failed} & notes
    assert tokens == {just_expired, active} and long_expired not in tokens

    async with db.get_sessionmaker()() as s:
        [entry] = (
            await s.execute(select(AuditLog).where(AuditLog.action == "retention.purged"))
        ).scalars()
    assert entry.actor_id is None  # done by the system
    assert entry.after == {"notifications": 2, "sessions": 1, "notifications_days": 90,
                           "sessions_days": 30}  # fmt: skip


async def test_periods_come_from_the_setting(make_user) -> None:  # type: ignore[no-untyped-def]
    alert = await _alert()
    week_old = await _message(alert, NotificationStatus.SENT, 8)
    async with db.get_sessionmaker()() as s:
        s.add(AppSetting(key="retention", value={"notifications_days": 7, "sessions_days": 1}))
        await s.commit()
    try:
        async with db.get_sessionmaker()() as s:
            assert (await purge_expired(s, NOW))["notifications"] == 1
        assert week_old not in (await _remaining())[0]
    finally:
        async with db.get_sessionmaker()() as s:
            await s.execute(delete(AppSetting).where(AppSetting.key == "retention"))
            await s.commit()


async def test_admins_set_the_periods_on_the_settings_screen(
    client: AsyncClient, make_user
) -> None:  # type: ignore[no-untyped-def]
    admin = await login(client, await make_user(Role.ADMIN))
    out = (await client.get("/api/v1/settings", headers=bearer(admin))).json()
    assert out["retention"] == {"notifications_days": 90, "sessions_days": 30}
    try:
        resp = await client.put("/api/v1/settings", headers=bearer(admin),
                                json={"retention": {"notifications_days": 30, "sessions_days": 7}})  # fmt: skip
        assert resp.json()["retention"] == {"notifications_days": 30, "sessions_days": 7}
        too_short = await client.put("/api/v1/settings", headers=bearer(admin),
                                     json={"retention": {"notifications_days": 1,
                                                         "sessions_days": 7}})  # fmt: skip
        assert too_short.status_code == 422
    finally:
        async with db.get_sessionmaker()() as s:
            await s.execute(delete(AppSetting).where(AppSetting.key == "retention"))
            await s.commit()


def test_cli_runs_the_purge() -> None:
    env = {"PATH": "/usr/bin:/bin"} | {k: v for k, v in os.environ.items() if k.startswith("GEO_")}
    out = subprocess.run(
        [sys.executable, "-m", "app.cli", "purge-expired"],
        cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True,
        timeout=60, check=False,
    )  # fmt: skip
    assert out.returncode == 0, out.stderr
    assert "Deleted 0 old alert message(s) and 0 expired session(s)" in out.stdout
