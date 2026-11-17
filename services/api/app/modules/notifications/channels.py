"""Delivery channels for alert notifications (E11-11).

- Email: any SMTP server, using the standard library (no extra dependency). Runs in a worker
  thread so the event loop never blocks.
- SMS: the open-source "SMS Gateway for Android" (Apache-2.0) HTTP API:
  ``POST <url>`` with Basic auth and ``{"textMessage": {"text": ...}, "phoneNumbers": [...]}``.

Errors raise ``DeliveryError`` with a short message that never contains credentials.
"""

from __future__ import annotations

import asyncio
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid

import httpx

from app.core.config import Settings

TIMEOUT_S = 10.0


class DeliveryError(Exception):
    """Sending failed; the notification is retried later."""


def email_configured(settings: Settings) -> bool:
    return bool(settings.smtp_host)


def sms_configured(settings: Settings) -> bool:
    return bool(settings.sms_gateway_url)


def _send_email_blocking(settings: Settings, to: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = to
    message["Subject"] = subject
    message["Message-ID"] = make_msgid(domain="geo-tagging")
    message.set_content(body)
    host, port = settings.smtp_host or "", settings.smtp_port
    context = ssl.create_default_context()
    try:
        if settings.smtp_security == "tls":
            client: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT_S, context=context)
        else:
            client = smtplib.SMTP(host, port, timeout=TIMEOUT_S)
        with client:
            if settings.smtp_security == "starttls":
                client.starttls(context=context)
            if settings.smtp_username and settings.smtp_password:
                client.login(settings.smtp_username, settings.smtp_password.get_secret_value())
            client.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        raise DeliveryError(f"SMTP: {type(exc).__name__}") from None


async def send_email(settings: Settings, to: str, subject: str, body: str) -> None:
    await asyncio.to_thread(_send_email_blocking, settings, to, subject, body)


async def send_sms(
    settings: Settings,
    to: str,
    text: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    auth: httpx.Auth | None = None
    if settings.sms_gateway_username and settings.sms_gateway_password:
        auth = httpx.BasicAuth(
            settings.sms_gateway_username, settings.sms_gateway_password.get_secret_value()
        )
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S, transport=transport) as client:
            resp = await client.post(
                settings.sms_gateway_url or "",
                json={"textMessage": {"text": text}, "phoneNumbers": [to]},
                auth=auth if auth is not None else httpx.USE_CLIENT_DEFAULT,
            )
    except httpx.HTTPError as exc:
        raise DeliveryError(f"SMS gateway: {type(exc).__name__}") from None
    if resp.status_code >= 300:
        raise DeliveryError(f"SMS gateway: HTTP {resp.status_code}")
