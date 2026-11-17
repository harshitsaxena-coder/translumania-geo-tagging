"""Alert notifications (E11-11): outbox, recipients, channels, retries, dispatcher."""

import asyncio
import json
import smtplib
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

import httpx
import pytest
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select

from app.core import db
from app.core.config import Settings, get_settings
from app.core.deps import _vision
from app.core.vision import VisionClient
from app.models import Alert, AppSetting, Notification, User
from app.models.enums import AlertSeverity, AlertStatus, AlertType, NotificationStatus, Role
from app.modules.notifications import channels
from app.modules.notifications import service as notify
from tests.conftest import login
from tests.test_visits import Vision, _body, _console, _photo, _visit

pytestmark = pytest.mark.usefixtures("storage_ready")
SMS_URL = "https://sms.example.test/3rdparty/v1/messages"


def configured(**changes: Any) -> Settings:
    return get_settings().model_copy(
        update={
            "smtp_host": "smtp.example.test", "smtp_port": 587, "smtp_security": "starttls",
            "smtp_username": "alerts", "smtp_password": SecretStr("smtp-pass"),
            "smtp_from": "Geo Tagging <alerts@example.test>",
            "sms_gateway_url": SMS_URL, "sms_gateway_username": "sms",
            "sms_gateway_password": SecretStr("sms-pass"),
            "admin_base_url": "https://admin.example.test", **changes,
        }
    )  # fmt: skip


def configured_for_app() -> Settings:
    """Dependency override (no parameters, so FastAPI doesn't treat any as request fields)."""
    return configured()


async def _admin(make_user, mobile: str | None = "+91 98000 00000", active: bool = True) -> User:  # type: ignore[no-untyped-def]
    account = await make_user(Role.ADMIN, active=active)
    async with db.get_sessionmaker()() as s:
        user = await s.get(User, account.user.id)
        assert user is not None
        user.mobile = mobile
        await s.commit()
        return user


async def _alert(severity: AlertSeverity = AlertSeverity.EXCEPTION) -> Alert:
    async with db.get_sessionmaker()() as s:
        alert = Alert(id=uuid.uuid4(), type=AlertType.LOCATION_MISMATCH, severity=severity,
                      status=AlertStatus.OPEN, title="Location mismatch",
                      message="You are 2.0 km from where this console was registered.",
                      details={}, created_at=datetime.now(UTC), updated_at=datetime.now(UTC))  # fmt: skip
        s.add(alert)
        await s.commit()
        return alert


async def _queue(settings: Settings, alert: Alert) -> int:
    async with db.get_sessionmaker()() as s:
        row = await s.get(Alert, alert.id)
        assert row is not None
        queued = await notify.enqueue_for_alert(s, settings, row, console="53941 at Ruby, Pune",
                                                serial="53941")  # fmt: skip
        await s.commit()
        return queued


async def _rows() -> list[Notification]:
    async with db.get_sessionmaker()() as s:
        return list(
            (await s.execute(select(Notification).order_by(Notification.channel))).scalars()
        )


# ---------------------------------------------------------------- who gets what


async def test_exception_alerts_email_and_text_every_active_admin(make_user) -> None:  # type: ignore[no-untyped-def]
    await _admin(make_user)
    await _admin(make_user, mobile="12345")  # not E.164: email only
    await _admin(make_user, active=False)  # inactive: nothing
    await make_user(Role.ENGINEER)  # not an admin: nothing
    assert await _queue(configured(), await _alert()) == 3
    rows = await _rows()
    assert sorted(r.channel.value for r in rows) == ["EMAIL", "EMAIL", "SMS"]
    sms = next(r for r in rows if r.channel.value == "SMS")
    assert sms.recipient == "+919800000000"
    assert (
        sms.body
        == "Geo Tagging Exception: Location mismatch, console 53941. Details in the dashboard."
    )
    email = next(r for r in rows if r.channel.value == "EMAIL")
    assert email.subject == "[Geo Tagging] Exception: Location mismatch · 53941 at Ruby, Pune"
    assert "https://admin.example.test/alerts?alert=" in email.body
    assert all(r.status == NotificationStatus.PENDING for r in rows)


async def test_review_alerts_are_email_only_by_default(make_user) -> None:  # type: ignore[no-untyped-def]
    await _admin(make_user)
    assert await _queue(configured(), await _alert(AlertSeverity.REVIEW)) == 1
    assert [r.channel.value for r in await _rows()] == ["EMAIL"]


async def test_channels_are_off_until_configured_or_when_disabled(make_user) -> None:  # type: ignore[no-untyped-def]
    await _admin(make_user)
    assert await _queue(get_settings(), await _alert()) == 0  # nothing configured
    async with db.get_sessionmaker()() as s:
        s.add(AppSetting(key="notifications", value={"email_enabled": False,
                                                     "sms_min_severity": "REVIEW"}))  # fmt: skip
        await s.commit()
    try:
        assert await _queue(configured(), await _alert(AlertSeverity.REVIEW)) == 1
        assert [r.channel.value for r in await _rows()] == ["SMS"]
    finally:
        async with db.get_sessionmaker()() as s:
            row = await s.get(AppSetting, "notifications")
            if row is not None:
                await s.delete(row)
                await s.commit()


def test_phone_numbers_and_sms_length() -> None:
    assert notify.phone_e164("+91 (980) 000-0000") == "+919800000000"
    assert notify.phone_e164("09800000000") is None
    assert notify.phone_e164(None) is None
    alert = Alert(severity=AlertSeverity.REVIEW, title="x" * 300)
    assert len(notify.sms_text(alert, "53941")) == 160


# ---------------------------------------------------------------- delivery


async def test_dispatch_sends_email_and_sms(make_user, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    await _admin(make_user)
    settings = configured()
    await _queue(settings, await _alert())
    sent_emails: list[tuple[str, str]] = []

    async def fake_email(_settings: Settings, to: str, subject: str, body: str) -> None:
        sent_emails.append((to, subject))

    monkeypatch.setattr(notify, "send_email", fake_email)
    requests: list[httpx.Request] = []

    def gateway(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(202, json={"id": "abc", "state": "Pending"})

    async with db.get_sessionmaker()() as s:
        counts = await notify.dispatch_due(s, settings, sms_transport=httpx.MockTransport(gateway))
    assert counts == {"sent": 2, "retry": 0, "failed": 0}
    assert len(sent_emails) == 1
    [req] = requests
    assert str(req.url) == SMS_URL
    assert req.headers["authorization"].startswith("Basic ")
    assert json.loads(req.content) == {
        "textMessage": {"text": "Geo Tagging Exception: Location mismatch, console 53941. "
                                "Details in the dashboard."},
        "phoneNumbers": ["+919800000000"],
    }  # fmt: skip
    assert all(r.status == NotificationStatus.SENT and r.sent_at for r in await _rows())


async def test_failures_retry_with_back_off_then_give_up(make_user, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    await _admin(make_user, mobile=None)
    settings = configured()
    await _queue(settings, await _alert())

    async def broken(*_: object) -> None:
        raise channels.DeliveryError("SMTP: ConnectionRefusedError")

    monkeypatch.setattr(notify, "send_email", broken)
    now = datetime.now(UTC)
    async with db.get_sessionmaker()() as s:
        assert (await notify.dispatch_due(s, settings, now=now))["retry"] == 1
    [row] = await _rows()
    assert row.status == NotificationStatus.PENDING and row.attempts == 1
    assert row.next_attempt_at == now + timedelta(seconds=60)
    assert row.last_error == "SMTP: ConnectionRefusedError"

    async with db.get_sessionmaker()() as s:  # not due yet: nothing happens
        assert await notify.dispatch_due(s, settings, now=now) == {
            "sent": 0,
            "retry": 0,
            "failed": 0,
        }
    later = now
    for _ in range(notify.MAX_ATTEMPTS - 1):
        later += timedelta(hours=3)
        async with db.get_sessionmaker()() as s:
            await notify.dispatch_due(s, settings, now=later)
    [row] = await _rows()
    assert row.status == NotificationStatus.FAILED and row.attempts == notify.MAX_ATTEMPTS


async def test_unconfigured_channel_at_send_time_is_a_retry(make_user) -> None:  # type: ignore[no-untyped-def]
    await _admin(make_user)
    await _queue(configured(), await _alert())
    async with db.get_sessionmaker()() as s:  # settings lost their channels since queuing
        counts = await notify.dispatch_due(s, get_settings())
    assert counts["retry"] == 2
    assert {r.last_error for r in await _rows()} == {
        "email is not configured",
        "SMS is not configured",
    }


async def test_sms_gateway_errors_are_retryable() -> None:
    settings = configured()
    with pytest.raises(channels.DeliveryError, match="HTTP 503"):
        await channels.send_sms(settings, "+919800000000", "hi",
                                transport=httpx.MockTransport(lambda _: httpx.Response(503)))  # fmt: skip

    def down(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(channels.DeliveryError, match="ConnectError"):
        await channels.send_sms(
            settings, "+919800000000", "hi", transport=httpx.MockTransport(down)
        )


class FakeSMTP:
    instances: ClassVar[list["FakeSMTP"]] = []
    fail: ClassVar[bool] = False

    def __init__(self, host: str, port: int, timeout: float, **kwargs: Any) -> None:
        self.host, self.port, self.calls = host, port, []
        self.ssl = "context" in kwargs
        FakeSMTP.instances.append(self)

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(self, *_: object) -> None:
        self.calls.append("quit")

    def starttls(self, context: object) -> None:
        self.calls.append("starttls")

    def login(self, user: str, password: str) -> None:
        self.calls.append(f"login:{user}")

    def send_message(self, message: Any) -> None:
        if FakeSMTP.fail:
            raise smtplib.SMTPRecipientsRefused({})
        self.calls.append(f"send:{message['To']}:{message['Subject']}")


@pytest.fixture
def fake_smtp(monkeypatch) -> Iterator[type[FakeSMTP]]:  # type: ignore[no-untyped-def]
    FakeSMTP.instances, FakeSMTP.fail = [], False
    monkeypatch.setattr(channels.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(channels.smtplib, "SMTP_SSL", FakeSMTP)
    yield FakeSMTP


async def test_smtp_uses_starttls_and_login(fake_smtp: type[FakeSMTP]) -> None:
    await channels.send_email(configured(), "ops@example.test", "Subject", "Body")
    [smtp] = fake_smtp.instances
    assert (smtp.host, smtp.port, smtp.ssl) == ("smtp.example.test", 587, False)
    assert smtp.calls == ["starttls", "login:alerts", "send:ops@example.test:Subject", "quit"]


async def test_smtp_tls_and_unauthenticated_relays(fake_smtp: type[FakeSMTP]) -> None:
    await channels.send_email(configured(smtp_security="tls", smtp_port=465), "a@x.test", "S", "B")
    await channels.send_email(
        configured(smtp_security="none", smtp_username=None, smtp_password=None),
        "a@x.test",
        "S",
        "B",
    )
    tls, plain = fake_smtp.instances
    assert tls.ssl and tls.calls[0].startswith("login")
    assert plain.calls == ["send:a@x.test:S", "quit"]  # Mailpit: no TLS, no login


async def test_smtp_errors_are_retryable(fake_smtp: type[FakeSMTP]) -> None:
    fake_smtp.fail = True
    with pytest.raises(channels.DeliveryError, match="SMTPRecipientsRefused"):
        await channels.send_email(configured(), "a@x.test", "S", "B")


async def test_background_dispatcher_runs_until_stopped() -> None:
    stop = asyncio.Event()
    settings = configured(notify_interval_seconds=1)
    task = asyncio.create_task(notify.run_dispatcher(db.get_sessionmaker(), settings, stop))
    await asyncio.sleep(0.2)
    stop.set()
    await asyncio.wait_for(task, timeout=3)
    assert task.done() and task.exception() is None


# ---------------------------------------------------------------- end to end


@pytest.fixture
def vision(app) -> Iterator[Vision]:  # type: ignore[no-untyped-def]
    fake = Vision()
    client = VisionClient(get_settings(), transport=httpx.MockTransport(fake.handler))
    app.dependency_overrides[_vision] = lambda: client
    yield fake
    app.dependency_overrides.pop(_vision, None)


async def test_a_visit_exception_queues_notifications(  # type: ignore[no-untyped-def]
    app, client: AsyncClient, make_user, vision: Vision
) -> None:
    await _admin(make_user)
    app.dependency_overrides[get_settings] = configured_for_app
    try:
        engineer = await login(client, await make_user(Role.ENGINEER))
        tag, _ = await _console()
        await _visit(client, engineer, _body(tag, await _photo(client, engineer), 2000))
        await _visit(client, engineer, _body(tag, await _photo(client, engineer), 2000))
    finally:
        app.dependency_overrides.pop(get_settings, None)
    rows = await _rows()
    # One alert (the repeat is grouped and not escalated): one email + one SMS, not four.
    assert sorted(r.channel.value for r in rows) == ["EMAIL", "SMS"]
