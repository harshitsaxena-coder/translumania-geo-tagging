"""Image uploads (E6-1): pre-signed PUT straight to S3-compatible storage (real SeaweedFS)."""

import re
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.core.security import (
    UploadTicket,
    create_upload_ticket,
    decode_access_token,
    decode_upload_ticket,
)
from app.core.storage import ObjectTooLargeError, Storage, get_storage
from app.models.enums import Role
from tests.conftest import bearer, login

UPLOADS = "/api/v1/uploads"
JPEG = b"\xff\xd8\xff\xe0" + b"0123456789" * 100 + b"\xff\xd9"  # 1006 bytes, JPEG markers
KEY = re.compile(r"^visit-photo/\d{4}/\d{2}/[0-9a-f]{32}\.jpg$")

pytestmark = pytest.mark.usefixtures("storage_ready")


def _storage() -> Storage:
    return get_storage(get_settings())


def _absolute(upload_url: str) -> str:
    """Same-origin path → storage URL (what the gateway / Vite proxy does in the browser)."""
    return f"{get_settings().s3_endpoint_url}{upload_url}"


@pytest.fixture
async def sales_token(client: AsyncClient, make_user) -> str:  # type: ignore[no-untyped-def]
    return await login(client, await make_user(Role.SALES))


async def _slot(client: AsyncClient, token: str, **overrides: object) -> httpx.Response:
    body = {"kind": "VISIT_PHOTO", "content_type": "image/jpeg", "size_bytes": len(JPEG)}
    return await client.post(UPLOADS, json={**body, **overrides}, headers=bearer(token))


async def test_field_user_gets_a_same_origin_presigned_slot(
    client: AsyncClient, sales_token: str
) -> None:
    resp = await _slot(client, sales_token)
    assert resp.status_code == 201, resp.text
    slot = resp.json()
    assert KEY.match(slot["key"])
    bucket = get_settings().s3_bucket
    assert slot["upload_url"].startswith(f"/{bucket}/{slot['key']}?")  # no host: proxied
    assert "X-Amz-Signature=" in slot["upload_url"]
    assert slot["method"] == "PUT" and slot["headers"] == {"Content-Type": "image/jpeg"}
    expires = datetime.fromisoformat(slot["expires_at"])
    assert timedelta(minutes=4) < expires - datetime.now(UTC) <= timedelta(minutes=5)

    ticket = decode_upload_ticket(get_settings(), slot["ticket"])
    assert ticket is not None
    assert (ticket.key, ticket.content_type, ticket.size_bytes, ticket.kind) == (
        slot["key"], "image/jpeg", len(JPEG), "VISIT_PHOTO",
    )  # fmt: skip


async def test_upload_with_the_slot_reaches_storage(client: AsyncClient, sales_token: str) -> None:
    slot = (await _slot(client, sales_token)).json()
    async with httpx.AsyncClient() as raw:
        put = await raw.put(_absolute(slot["upload_url"]), content=JPEG, headers=slot["headers"])
    assert put.status_code == 200, put.text

    stored = await _storage().head(slot["key"])
    assert stored is not None
    assert (stored.size_bytes, stored.content_type) == (len(JPEG), "image/jpeg")
    assert await _storage().read(slot["key"], max_bytes=len(JPEG)) == JPEG


@pytest.mark.parametrize(
    ("body", "headers"),
    [
        (JPEG + b"extra", {"Content-Type": "image/jpeg"}),  # bigger than declared
        (JPEG[:-10], {"Content-Type": "image/jpeg"}),  # smaller than declared
        (JPEG, {"Content-Type": "text/html"}),  # different type than declared
    ],
)
async def test_storage_rejects_anything_but_the_declared_file(  # type: ignore[no-untyped-def]
    client: AsyncClient, sales_token: str, body, headers
) -> None:
    slot = (await _slot(client, sales_token)).json()
    async with httpx.AsyncClient() as raw:
        put = await raw.put(_absolute(slot["upload_url"]), content=body, headers=headers)
    assert put.status_code in (400, 403), put.text
    assert await _storage().head(slot["key"]) is None


async def test_tampered_or_reused_key_is_rejected(client: AsyncClient, sales_token: str) -> None:
    slot = (await _slot(client, sales_token)).json()
    other_key = slot["upload_url"].replace(slot["key"], slot["key"].replace(".jpg", "x.jpg"))
    async with httpx.AsyncClient() as raw:
        put = await raw.put(_absolute(other_key), content=JPEG, headers=slot["headers"])
    assert put.status_code == 403


@pytest.mark.parametrize(
    ("override", "field"),
    [
        ({"size_bytes": 8 * 1024 * 1024 + 1}, "size_bytes"),
        ({"size_bytes": 0}, "size_bytes"),
        ({"content_type": "image/gif"}, "content_type"),
        ({"content_type": "text/html"}, "content_type"),
        ({"kind": "SELFIE"}, "kind"),
        ({"key": "evil/path.jpg"}, "key"),  # clients can't choose the key
    ],
)
async def test_invalid_requests_are_refused(  # type: ignore[no-untyped-def]
    client: AsyncClient, sales_token: str, override, field
) -> None:
    resp = await _slot(client, sales_token, **override)
    assert resp.status_code == 422
    assert field in {d["field"] for d in resp.json()["error"]["details"]}


@pytest.mark.parametrize("role", [Role.ADMIN, Role.VIEWER])
async def test_only_field_roles_upload(client: AsyncClient, make_user, role: Role) -> None:
    token = await login(client, await make_user(role))
    assert (await _slot(client, token)).status_code == 403
    assert (await client.post(UPLOADS, json={})).status_code == 401


async def test_engineers_can_upload_too(client: AsyncClient, make_user) -> None:
    token = await login(client, await make_user(Role.ENGINEER))
    resp = await _slot(client, token, kind="LABEL_PHOTO", content_type="image/png")
    assert resp.status_code == 201
    assert resp.json()["key"].startswith("label-photo/") and resp.json()["key"].endswith(".png")


def test_tickets_and_access_tokens_are_not_interchangeable() -> None:
    settings = get_settings()
    ticket = UploadTicket(
        __import__("uuid").uuid4(), "visit-photo/2026/11/x.jpg", "image/jpeg", 10, "VISIT_PHOTO"
    )
    encoded = create_upload_ticket(settings, ticket, 300)
    assert decode_upload_ticket(settings, encoded) == ticket
    assert decode_access_token(settings, encoded) is None  # a ticket is not a login
    assert decode_upload_ticket(settings, encoded[:-2] + "xx") is None  # tampered
    assert decode_upload_ticket(settings, "not-a-jwt") is None


async def test_signed_download_url_serves_the_object(client: AsyncClient, sales_token: str) -> None:
    slot = (await _slot(client, sales_token)).json()
    async with httpx.AsyncClient() as raw:
        await raw.put(_absolute(slot["upload_url"]), content=JPEG, headers=slot["headers"])
        url = _storage().presign_get(slot["key"], download_name="TG-0001.jpg")
        assert url.startswith(f"/{get_settings().s3_bucket}/")
        got = await raw.get(_absolute(url))
        unsigned = await raw.get(_absolute(url.split("?")[0]))
    assert got.status_code == 200 and got.content == JPEG
    assert 'filename="TG-0001.jpg"' in got.headers.get("content-disposition", "")
    assert unsigned.status_code == 403  # nothing is publicly readable


async def test_direct_mode_returns_absolute_urls_and_read_limits() -> None:
    direct = Storage(get_settings().model_copy(update={"s3_same_origin": False}))
    assert direct.presign_get("visit-photo/x.jpg").startswith("http://")
    assert await direct.head("visit-photo/does-not-exist.jpg") is None
    assert await direct.ping() is True

    key = "visit-photo/2026/11/limit-test.jpg"
    direct._client.put_object(Bucket=direct.bucket, Key=key, Body=JPEG)
    with pytest.raises(ObjectTooLargeError):
        await direct.read(key, max_bytes=100)
    await direct.delete(key)
    assert await direct.head(key) is None

    offline = Storage(
        get_settings().model_copy(
            update={"s3_endpoint_url": "http://127.0.0.1:9", "s3_bucket": "x1x"}
        )
    )
    assert await offline.ping() is False
