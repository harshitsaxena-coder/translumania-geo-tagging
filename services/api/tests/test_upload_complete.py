"""Finishing uploads (E6-2) and duplicate detection (E6-3), on real storage + a scripted vision."""

import asyncio
import hashlib
import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select, text

from app.core import db
from app.core.config import get_settings
from app.core.deps import _vision
from app.core.logging import request_id_var
from app.core.storage import get_storage
from app.core.vision import VisionClient, VisionRejectedError, VisionUnavailableError
from app.models import AuditLog, VisitImage
from app.models.enums import Role
from tests.conftest import bearer, login

UPLOADS = "/api/v1/uploads"
pytestmark = pytest.mark.usefixtures("storage_ready")


@dataclass
class FakeVision:
    """Stands in for the vision service at the HTTP boundary; tests script its answers."""

    blur: float = 250.0
    brightness: float = 130.0
    phash: str | None = None  # default: derived from the bytes
    status: int = 200
    fail: bool = False
    requests: list[httpx.Request] = field(default_factory=list)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail:
            raise httpx.ConnectError("vision down")
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"code": "invalid_image"}})
        body = request.content
        digest = hashlib.sha256(body).hexdigest()
        return httpx.Response(
            200,
            json={
                "sha256": digest,
                "size_bytes": len(body),
                "format": "JPEG",
                "width": 1204,
                "height": 1600,
                "blur_score": self.blur,
                "brightness": self.brightness,
                "phash": self.phash or digest[:16],
                "exif_taken_at": None,
            },
        )


@pytest.fixture
def vision(app) -> Iterator[FakeVision]:  # type: ignore[no-untyped-def]
    fake = FakeVision()
    client = VisionClient(get_settings(), transport=httpx.MockTransport(fake.handler))
    app.dependency_overrides[_vision] = lambda: client
    yield fake
    app.dependency_overrides.pop(_vision, None)


@pytest.fixture
async def sales(client: AsyncClient, make_user) -> str:  # type: ignore[no-untyped-def]
    return await login(client, await make_user(Role.SALES))


def _photo(tag: str = "") -> bytes:
    return b"\xff\xd8\xff\xe0" + (tag or uuid.uuid4().hex).encode() * 50 + b"\xff\xd9"


async def _upload(client: AsyncClient, token: str, data: bytes, kind: str = "VISIT_PHOTO") -> str:
    """Slot + PUT to storage, like the phone does. Returns the ticket."""
    slot = (
        await client.post(
            UPLOADS,
            json={"kind": kind, "content_type": "image/jpeg", "size_bytes": len(data)},
            headers=bearer(token),
        )
    ).json()
    async with httpx.AsyncClient() as raw:
        put = await raw.put(
            f"{get_settings().s3_endpoint_url}{slot['upload_url']}",
            content=data,
            headers=slot["headers"],
        )
    assert put.status_code == 200
    return str(slot["ticket"])


async def _complete(client: AsyncClient, token: str, ticket: str) -> httpx.Response:
    return await client.post(f"{UPLOADS}/complete", json={"ticket": ticket}, headers=bearer(token))


async def test_completed_upload_is_checked_and_stored_as_pending(
    client: AsyncClient, sales: str, vision: FakeVision
) -> None:
    data = _photo()
    ticket = await _upload(client, sales, data, kind="LABEL_PHOTO")
    resp = await _complete(client, sales, ticket)
    assert resp.status_code == 200, resp.text
    image = resp.json()
    assert image["kind"] == "LABEL_PHOTO" and image["size_bytes"] == len(data)
    assert image["checks"] == {"blur_ok": True, "brightness_ok": True, "duplicate": None}
    assert image["warnings"] == []
    assert (image["width"], image["height"], image["blur_score"]) == (1204, 1600, 250.0)

    sent = vision.requests[0]
    assert sent.content == data  # the stored bytes went to vision
    assert (
        sent.headers["x-internal-token"] == get_settings().vision_shared_secret.get_secret_value()
    )
    assert sent.headers["x-request-id"] == resp.headers["x-request-id"]  # traceable end to end

    async with db.get_sessionmaker()() as s:
        row = await s.get(VisitImage, uuid.UUID(image["id"]))
        assert row is not None and row.visit_id is None  # pending until E8/E9 attach it
        assert row.sha256 == hashlib.sha256(data).hexdigest()
        actions = (await s.execute(select(AuditLog.action))).scalars().all()
    assert "image.uploaded" in actions


async def test_completion_is_idempotent(
    client: AsyncClient, sales: str, vision: FakeVision
) -> None:
    ticket = await _upload(client, sales, _photo())
    first = (await _complete(client, sales, ticket)).json()
    second = await _complete(client, sales, ticket)  # the phone retries after a dropped reply
    assert second.status_code == 200 and second.json()["id"] == first["id"]
    assert len(vision.requests) == 1
    async with db.get_sessionmaker()() as s:
        count = (await s.execute(text("select count(*) from visit_images"))).scalar_one()
    assert count == 1


async def test_concurrent_completions_store_one_image(
    client: AsyncClient, sales: str, vision: FakeVision
) -> None:
    ticket = await _upload(client, sales, _photo())
    results = await asyncio.gather(*[_complete(client, sales, ticket) for _ in range(3)])
    assert {r.status_code for r in results} == {200}
    assert len({r.json()["id"] for r in results}) == 1


@pytest.mark.parametrize(
    ("blur", "brightness", "flag", "warning"),
    [
        (20.0, 130.0, "blur_ok", "blurry"),
        (250.0, 15.0, "brightness_ok", "too dark"),
        (250.0, 250.0, "brightness_ok", "overexposed"),
    ],
)
async def test_poor_photos_are_flagged_with_plain_language(  # type: ignore[no-untyped-def]
    client: AsyncClient, sales: str, vision: FakeVision, blur, brightness, flag, warning
) -> None:
    vision.blur, vision.brightness = blur, brightness
    image = (await _complete(client, sales, await _upload(client, sales, _photo()))).json()
    assert image["checks"][flag] is False
    assert any(warning in w for w in image["warnings"])


async def test_thresholds_come_from_app_settings(
    client: AsyncClient, sales: str, vision: FakeVision
) -> None:
    vision.blur = 100.0
    async with db.get_sessionmaker()() as s:
        await s.execute(
            text("update app_settings set value = value || '{\"min_blur_score\": 150}' "
                 "where key = 'image_quality'")
        )  # fmt: skip
        await s.commit()
    try:
        image = (await _complete(client, sales, await _upload(client, sales, _photo()))).json()
        assert image["checks"]["blur_ok"] is False  # 100 < 150 (default 60 would pass)
    finally:
        async with db.get_sessionmaker()() as s:
            await s.execute(
                text("update app_settings set value = value || '{\"min_blur_score\": 60}' "
                     "where key = 'image_quality'")
            )  # fmt: skip
            await s.commit()


async def test_reused_photo_is_detected_exactly(
    client: AsyncClient, sales: str, vision: FakeVision, make_user
) -> None:
    data = _photo("same-bytes")
    first = (await _complete(client, sales, await _upload(client, sales, data))).json()
    other = await login(client, await make_user(Role.ENGINEER))  # any user, any console
    again = (await _complete(client, other, await _upload(client, other, data))).json()
    assert again["checks"]["duplicate"] == {"image_id": first["id"], "exact": True, "distance": 0}
    assert any("already uploaded" in w for w in again["warnings"])


@pytest.mark.parametrize(("flipped_bits", "duplicate"), [(3, True), (6, True), (7, False)])
async def test_near_duplicates_by_perceptual_hash(  # type: ignore[no-untyped-def]
    client: AsyncClient, sales: str, vision: FakeVision, flipped_bits, duplicate
) -> None:
    base = 0xF55E88E0D41787A5  # real pHash of label 53941 (high bit set: signed storage)
    vision.phash = f"{base:016x}"
    first = (await _complete(client, sales, await _upload(client, sales, _photo()))).json()
    vision.phash = f"{base ^ ((1 << flipped_bits) - 1):016x}"
    second = (await _complete(client, sales, await _upload(client, sales, _photo()))).json()
    match = second["checks"]["duplicate"]
    if duplicate:
        assert match == {"image_id": first["id"], "exact": False, "distance": flipped_bits}
    else:
        assert match is None


async def test_upload_that_never_arrived(
    client: AsyncClient, sales: str, vision: FakeVision
) -> None:
    data = _photo()
    slot = (
        await client.post(
            UPLOADS,
            json={"kind": "VISIT_PHOTO", "content_type": "image/jpeg", "size_bytes": len(data)},
            headers=bearer(sales),
        )
    ).json()
    resp = await _complete(client, sales, slot["ticket"])  # no PUT happened
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "upload_not_found"


async def test_tickets_are_personal_and_tamper_proof(
    client: AsyncClient, sales: str, vision: FakeVision, make_user
) -> None:
    ticket = await _upload(client, sales, _photo())
    thief = await login(client, await make_user(Role.SALES))
    assert (await _complete(client, thief, ticket)).status_code == 403
    bad = await _complete(client, sales, ticket[:-3] + "abc")
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_ticket"


async def test_object_swapped_behind_the_ticket_is_rejected(
    client: AsyncClient, sales: str, vision: FakeVision
) -> None:
    data = _photo()
    ticket = await _upload(client, sales, data)
    from app.core.security import decode_upload_ticket  # noqa: PLC0415

    key = decode_upload_ticket(get_settings(), ticket).key  # type: ignore[union-attr]
    storage = get_storage(get_settings())
    storage._client.put_object(
        Bucket=storage.bucket, Key=key, Body=data + b"tampered", ContentType="image/jpeg"
    )
    resp = await _complete(client, sales, ticket)
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "upload_mismatch"
    assert await storage.head(key) is None  # removed


async def test_vision_rejection_and_outage(
    client: AsyncClient, sales: str, vision: FakeVision
) -> None:
    storage = get_storage(get_settings())
    from app.core.security import decode_upload_ticket  # noqa: PLC0415

    vision.status = 422
    ticket = await _upload(client, sales, _photo())
    resp = await _complete(client, sales, ticket)
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "invalid_image"
    assert await storage.head(decode_upload_ticket(get_settings(), ticket).key) is None  # type: ignore[union-attr]

    vision.status, vision.fail = 200, True
    ticket = await _upload(client, sales, _photo())
    resp = await _complete(client, sales, ticket)
    assert resp.status_code == 503 and resp.json()["error"]["code"] == "vision_unavailable"
    key = decode_upload_ticket(get_settings(), ticket).key  # type: ignore[union-attr]
    assert await storage.head(key) is not None  # kept: the phone can retry

    vision.fail = False  # vision back: the same ticket now completes
    assert (await _complete(client, sales, ticket)).status_code == 200


@pytest.mark.parametrize("role", [Role.ADMIN, Role.VIEWER])
async def test_only_field_roles_complete(client: AsyncClient, make_user, role: Role) -> None:
    token = await login(client, await make_user(role))
    resp = await client.post(
        f"{UPLOADS}/complete", json={"ticket": "x" * 30}, headers=bearer(token)
    )
    assert resp.status_code == 403


async def test_vision_client_errors_and_request_id() -> None:
    seen: dict[str, Any] = {}

    def server_error(request: httpx.Request) -> httpx.Response:
        seen["rid"] = request.headers.get("x-request-id")
        return httpx.Response(500, text="boom")

    client = VisionClient(get_settings(), transport=httpx.MockTransport(server_error))
    token = request_id_var.set("req-abcdef12")
    try:
        with pytest.raises(VisionUnavailableError):
            await client.quality(b"x", "image/jpeg")
    finally:
        request_id_var.reset(token)
    assert seen["rid"] == "req-abcdef12"

    too_big = VisionClient(
        get_settings(),
        transport=httpx.MockTransport(
            lambda r: httpx.Response(413, content=json.dumps({"error": {"code": "too_large"}}))
        ),
    )
    with pytest.raises(VisionRejectedError) as exc:
        await too_big.quality(b"x", "image/jpeg")
    assert exc.value.code == "too_large"
    await client.aclose()
    await too_big.aclose()
