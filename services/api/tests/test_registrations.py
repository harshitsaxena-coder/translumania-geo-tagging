"""Console registration (E8-1, E8-2, E8-4) on real PostgreSQL + real storage, scripted vision."""

import asyncio
import hashlib
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select, text, update

from app.core import db
from app.core.config import get_settings
from app.core.deps import _vision
from app.core.security import hash_token, new_tag_token
from app.core.storage import get_storage
from app.core.vision import VisionClient
from app.models import AppSetting, Asset, AuditLog, Hospital, NfcTag, Visit, VisitImage
from app.models.enums import HospitalStatus, Role, TagStatus
from app.modules.registrations.service import cleanup_unattached
from app.modules.tags import service as tag_service
from tests.conftest import bearer, login

pytestmark = pytest.mark.usefixtures("storage_ready")
PUNE = (18.5204, 73.8567)


def reading(serial: str = "53941", ref: str | None = "825Dx", mfg: str | None = "2024-08-01",
            match: bool | None = True) -> dict[str, Any]:  # fmt: skip
    return {
        "serial": {"value": serial, "source": "barcode", "barcode": serial, "ocr": serial,
                   "match": match, "confidence": 1.0},
        "ref": {"value": ref, "raw": ref, "confidence": 0.99, "allowed": ref is not None},
        "mfg_date": {"value": mfg, "raw": mfg, "confidence": 0.99},
        "barcode_strategy": "full",
        "boxes": [{"text": "REF", "score": 1.0, "box": [[0, 0], [1, 0], [1, 1], [0, 1]]}],
        "timings_ms": {"ocr": 900.0, "barcode": 10.0},
    }  # fmt: skip


@dataclass
class Vision:
    label: dict[str, Any] = field(default_factory=reading)
    label_status: int = 200
    requests: list[httpx.Request] = field(default_factory=list)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/v1/label":
            if self.label_status != 200:
                return httpx.Response(self.label_status, json={"error": {"code": "invalid_image"}})
            return httpx.Response(200, json=self.label)
        body = request.content
        digest = hashlib.sha256(body).hexdigest()
        return httpx.Response(200, json={
            "sha256": digest, "size_bytes": len(body), "format": "JPEG", "width": 1204,
            "height": 1600, "blur_score": 250.0, "brightness": 130.0, "phash": digest[:16],
            "exif_taken_at": None,
        })  # fmt: skip

    def label_calls(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.path == "/v1/label"]


@pytest.fixture
def vision(app) -> Iterator[Vision]:  # type: ignore[no-untyped-def]
    fake = Vision()
    client = VisionClient(get_settings(), transport=httpx.MockTransport(fake.handler))
    app.dependency_overrides[_vision] = lambda: client
    yield fake
    app.dependency_overrides.pop(_vision, None)


@pytest.fixture
async def sales(client: AsyncClient, make_user) -> str:  # type: ignore[no-untyped-def]
    return await login(client, await make_user(Role.SALES))


async def _tag(status: TagStatus = TagStatus.UNASSIGNED) -> str:
    token = new_tag_token()
    async with db.get_sessionmaker()() as s:
        number = (await s.execute(text("SELECT nextval('nfc_tag_code_seq')"))).scalar_one()
        s.add(
            NfcTag(
                code=tag_service.format_code(number), token_hash=hash_token(token), status=status
            )
        )
        await s.commit()
    return token


async def _hospital(
    status: HospitalStatus = HospitalStatus.ACTIVE, creator: uuid.UUID | None = None
) -> str:
    async with db.get_sessionmaker()() as s:
        h = Hospital(name=f"Ruby Hall {uuid.uuid4().hex[:6]}", city="Pune", lat=18.531, lng=73.877,
                     status=status, created_by_id=creator)  # fmt: skip
        s.add(h)
        await s.commit()
        return str(h.id)


async def _photo(client: AsyncClient, token: str, kind: str) -> str:
    data = b"\xff\xd8\xff\xe0" + uuid.uuid4().hex.encode() * 40 + b"\xff\xd9"
    slot = (await client.post("/api/v1/uploads", headers=bearer(token),
            json={"kind": kind, "content_type": "image/jpeg", "size_bytes": len(data)})).json()  # fmt: skip
    async with httpx.AsyncClient() as raw:
        assert (await raw.put(f"{get_settings().s3_endpoint_url}{slot['upload_url']}",
                              content=data, headers=slot["headers"])).status_code == 200  # fmt: skip
    done = await client.post("/api/v1/uploads/complete", json={"ticket": slot["ticket"]},
                             headers=bearer(token))  # fmt: skip
    assert done.status_code == 200, done.text
    return str(done.json()["id"])


async def _prefill(client: AsyncClient, token: str, image_id: str) -> httpx.Response:
    return await client.post("/api/v1/registrations/prefill", json={"image_id": image_id},
                             headers=bearer(token))  # fmt: skip


async def _ready(client: AsyncClient, token: str) -> dict[str, Any]:
    """Photos uploaded + label prefilled, as the phone has them before submitting."""
    label = await _photo(client, token, "LABEL_PHOTO")
    assert (await _prefill(client, token, label)).status_code == 200
    return {
        "submission_id": str(uuid.uuid4()),
        "tag_token": await _tag(),
        "label_image_id": label,
        "photo_image_id": await _photo(client, token, "VISIT_PHOTO"),
        "serial_number": "53941",
        "ref_number": "825Dx",
        "mfg_date": "2024-08-01",
        "hospital_id": await _hospital(),
        "floor": "2",
        "room": "Cath Lab 1",
        "exact_location": "Left of the door",
        "condition": "GOOD",
        "lat": PUNE[0],
        "lng": PUNE[1],
        "gps_accuracy_m": 12.0,
        "captured_at": datetime.now(UTC).isoformat(),
    }


async def _register(client: AsyncClient, token: str, body: dict[str, Any]) -> httpx.Response:
    return await client.post("/api/v1/registrations", json=body, headers=bearer(token))


async def _actions() -> list[str]:
    async with db.get_sessionmaker()() as s:
        return list((await s.execute(select(AuditLog.action).order_by(AuditLog.id))).scalars())


# ---------------------------------------------------------------- prefill (E8-2)


async def test_prefill_suggests_fields_and_reads_each_photo_once(
    client: AsyncClient, sales: str, vision: Vision
) -> None:
    label = await _photo(client, sales, "LABEL_PHOTO")
    resp = await _prefill(client, sales, label)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["serial"] == {"value": "53941", "source": "barcode", "barcode": "53941",
                              "ocr": "53941", "match": True, "confidence": 1.0}  # fmt: skip
    assert body["ref"] == {"value": "825Dx", "raw": "825Dx", "allowed": True, "confidence": 0.99,
                           "options": ["825D", "825Dx"]}  # fmt: skip
    assert body["mfg_date"]["value"] == "2024-08-01"

    sent = vision.label_calls()[0]
    assert sent.url.params.get_list("allowed_ref") == ["825D", "825Dx"]  # from app_settings
    again = await _prefill(client, sales, label)  # page reloaded
    assert again.json() == body and len(vision.label_calls()) == 1  # no second OCR
    assert "image.label_read" in await _actions()


async def test_prefill_refuses_wrong_photos(
    client: AsyncClient, sales: str, vision: Vision, make_user
) -> None:
    photo = await _photo(client, sales, "VISIT_PHOTO")
    assert (await _prefill(client, sales, photo)).status_code == 422  # not a label photo
    label = await _photo(client, sales, "LABEL_PHOTO")
    other = await login(client, await make_user(Role.SALES))
    assert (await _prefill(client, other, label)).json()["error"]["code"] == "image_not_found"
    missing = await _prefill(client, sales, str(uuid.uuid4()))
    assert missing.status_code == 404


@pytest.mark.parametrize(("status", "code", "http"), [(503, "vision_unavailable", 503),
                                                      (422, "invalid_image", 422)])  # fmt: skip
async def test_prefill_when_vision_fails(  # type: ignore[no-untyped-def]
    client: AsyncClient, sales: str, vision: Vision, status, code, http
) -> None:
    label = await _photo(client, sales, "LABEL_PHOTO")
    vision.label_status = status
    resp = await _prefill(client, sales, label)
    assert resp.status_code == http and resp.json()["error"]["code"] == code
    vision.label_status = 200
    assert (await _prefill(client, sales, label)).status_code == 200  # retry works


# ---------------------------------------------------------------- registration (E8-1, E8-4)


async def test_registration_creates_the_console_and_activates_the_tag(
    client: AsyncClient, sales: str, vision: Vision, make_user
) -> None:
    body = await _ready(client, sales)
    resp = await _register(client, sales, body)
    assert resp.status_code == 201, resp.text
    out = resp.json()
    assert out["asset"]["serial_number"] == "53941" and out["asset"]["ref_number"] == "825Dx"
    assert out["asset"]["status"] == "PENDING_VERIFICATION"
    assert out["asset"]["hospital"]["city"] == "Pune" and out["asset"]["room"] == "Cath Lab 1"
    assert out["tag"]["status"] == "ACTIVE"
    assert out["flags"] == [] and out["corrected_fields"] == {}

    async with db.get_sessionmaker()() as s:
        asset = await s.get(Asset, uuid.UUID(out["asset"]["id"]))
        visit = await s.get(Visit, uuid.UUID(out["visit_id"]))
        images = (
            (await s.execute(select(VisitImage).where(VisitImage.visit_id == visit.id)))
            .scalars()
            .all()
        )  # type: ignore[union-attr]
    assert asset is not None and (asset.baseline_lat, asset.baseline_lng) == PUNE
    assert asset.mfg_date == date(2024, 8, 1) and asset.registered_by_id is not None
    assert (
        visit is not None
        and visit.type.value == "REGISTRATION"
        and visit.entry_method.value == "NFC"
    )
    assert visit.ocr_raw is not None and visit.ocr_raw["serial"]["value"] == "53941"
    assert visit.ocr_fields == {
        "serial_number": "53941",
        "ref_number": "825Dx",
        "mfg_date": "2024-08-01",
    }
    assert visit.corrected_fields is None and visit.gps_accuracy_m == 12.0
    assert len(images) == 2  # both photos attached
    actions = await _actions()
    for action in ("asset.registered", "tag.assigned", "visit.created"):
        assert action in actions
    assert "registration.fields_corrected" not in actions

    # The tag now opens the console for an engineer.
    engineer = await login(client, await make_user(Role.ENGINEER))
    tap = await client.post("/api/v1/tags/resolve", json={"token": body["tag_token"]},
                            headers=bearer(engineer))  # fmt: skip
    assert tap.json()["outcome"] == "ready_to_verify"
    assert tap.json()["asset"]["serial_number"] == "53941"


async def test_corrections_are_computed_on_the_server_and_audited(
    client: AsyncClient, sales: str, vision: Vision
) -> None:
    body = await _ready(client, sales)
    body.update(serial_number=" 53947 ", ref_number="825D")  # user overrode the reading
    out = (await _register(client, sales, body)).json()
    assert out["asset"]["serial_number"] == "53947"
    assert out["corrected_fields"] == {
        "serial_number": {"suggested": "53941", "submitted": "53947"},
        "ref_number": {"suggested": "825Dx", "submitted": "825D"},
    }
    assert "serial_corrected" in out["flags"]
    assert "registration.fields_corrected" in await _actions()


async def test_typed_values_where_nothing_was_read(
    client: AsyncClient, sales: str, vision: Vision
) -> None:
    vision.label = reading(ref=None, mfg=None)  # label text unreadable
    body = await _ready(client, sales)
    out = (await _register(client, sales, body)).json()
    assert out["corrected_fields"] == {
        "ref_number": {"suggested": None, "submitted": "825Dx"},
        "mfg_date": {"suggested": None, "submitted": "2024-08-01"},
    }
    assert "registration.fields_corrected" not in await _actions()  # typed, not corrected


@pytest.mark.parametrize(
    ("change", "flag", "stored_ref"),
    [
        ({"ref_number": "830X"}, "ref_not_allowed", "830X"),
        ({"ref_number": "825dx"}, None, "825Dx"),  # canonical spelling, no flag
        ({"gps_accuracy_m": 85.0}, "gps_weak", "825Dx"),
    ],
)
async def test_flags_for_review(  # type: ignore[no-untyped-def]
    client: AsyncClient, sales: str, vision: Vision, change, flag, stored_ref
) -> None:
    body = await _ready(client, sales)
    body.update(change)
    out = (await _register(client, sales, body)).json()
    assert out["asset"]["ref_number"] == stored_ref
    if flag:
        assert flag in out["flags"]
    else:
        assert out["flags"] == []


async def test_own_pending_hospital_is_allowed_and_flagged(
    client: AsyncClient, vision: Vision, make_user
) -> None:
    account = await make_user(Role.SALES)
    token = await login(client, account)
    body = await _ready(client, token)
    body["hospital_id"] = await _hospital(HospitalStatus.PENDING_REVIEW, account.user.id)
    out = (await _register(client, token, body)).json()
    assert "hospital_pending_review" in out["flags"]

    body2 = await _ready(client, token)
    body2.update(serial_number="99999", hospital_id=await _hospital(HospitalStatus.PENDING_REVIEW))
    resp = await _register(client, token, body2)  # someone else's pending hospital
    assert resp.status_code == 404 and resp.json()["error"]["code"] == "hospital_not_found"


async def test_barcode_ocr_disagreement_is_flagged(
    client: AsyncClient, sales: str, vision: Vision
) -> None:
    vision.label = reading(match=False)
    out = (await _register(client, sales, await _ready(client, sales))).json()
    assert "serial_barcode_ocr_mismatch" in out["flags"]


async def test_resubmitting_returns_the_first_result(
    client: AsyncClient, sales: str, vision: Vision, make_user
) -> None:
    body = await _ready(client, sales)
    first = await _register(client, sales, body)
    second = await _register(client, sales, body)  # dropped response, phone retries
    assert second.status_code == 201 and second.json() == first.json()
    async with db.get_sessionmaker()() as s:
        assert (await s.execute(text("select count(*) from assets"))).scalar_one() == 1
    thief = await login(client, await make_user(Role.SALES))
    stolen = await _register(client, thief, body)
    assert stolen.status_code == 409 and stolen.json()["error"]["code"] == "submission_conflict"


async def test_refusals(client: AsyncClient, sales: str, vision: Vision) -> None:
    body = await _ready(client, sales)
    assert (await _register(client, sales, body)).status_code == 201

    reuse = await _ready(client, sales)
    reuse.update(tag_token=body["tag_token"], serial_number="11111")
    tag_taken = await _register(client, sales, reuse)
    assert tag_taken.status_code == 409 and tag_taken.json()["error"]["code"] == "invalid_tag_state"

    dup = await _ready(client, sales)  # new tag, same serial
    serial_taken = await _register(client, sales, dup)
    assert serial_taken.json()["error"]["code"] == "serial_already_registered"

    used = await _ready(client, sales)
    used.update(serial_number="22222", label_image_id=body["label_image_id"])
    assert (await _register(client, sales, used)).json()["error"]["code"] == "image_in_use"

    same = await _ready(client, sales)
    same.update(serial_number="33333", photo_image_id=same["label_image_id"])
    assert (await _register(client, sales, same)).status_code == 422

    unknown = await _ready(client, sales)
    unknown.update(serial_number="44444", tag_token=new_tag_token())
    assert (await _register(client, sales, unknown)).json()["error"]["code"] == "tag_not_found"

    future = await _ready(client, sales)
    future.update(serial_number="55555", mfg_date=(date.today() + timedelta(days=2)).isoformat())
    assert (await _register(client, sales, future)).status_code == 422


async def test_label_photo_must_be_read_first(
    client: AsyncClient, sales: str, vision: Vision
) -> None:
    body = await _ready(client, sales)
    body["label_image_id"] = await _photo(client, sales, "LABEL_PHOTO")  # never prefilled
    resp = await _register(client, sales, body)
    assert resp.status_code == 422
    assert resp.json()["error"]["details"][0]["field"] == "label_image_id"


async def test_revoked_tag_cannot_be_registered(
    client: AsyncClient, sales: str, vision: Vision
) -> None:
    body = await _ready(client, sales)
    body["tag_token"] = await _tag(TagStatus.REVOKED)
    resp = await _register(client, sales, body)
    assert resp.status_code == 409 and "revoked" in resp.json()["error"]["message"]


async def test_two_phones_registering_one_tag(
    client: AsyncClient, sales: str, vision: Vision
) -> None:
    a = await _ready(client, sales)
    b = await _ready(client, sales)
    b.update(tag_token=a["tag_token"], serial_number="66666")
    results = await asyncio.gather(_register(client, sales, a), _register(client, sales, b))
    assert sorted(r.status_code for r in results) == [201, 409]


@pytest.mark.parametrize("role", [Role.ENGINEER, Role.ADMIN, Role.VIEWER])
async def test_only_sales_register(client: AsyncClient, make_user, role: Role) -> None:
    token = await login(client, await make_user(role))
    resp = await client.post("/api/v1/registrations", json={}, headers=bearer(token))
    assert resp.status_code == 403


# ---------------------------------------------------------------- cleanup of abandoned photos


async def test_cleanup_removes_only_old_unattached_photos(
    client: AsyncClient, sales: str, vision: Vision
) -> None:
    body = await _ready(client, sales)
    await _register(client, sales, body)  # attaches 2 photos
    old = await _photo(client, sales, "VISIT_PHOTO")
    fresh = await _photo(client, sales, "VISIT_PHOTO")
    async with db.get_sessionmaker()() as s:
        await s.execute(update(VisitImage).where(VisitImage.id == uuid.UUID(old))
                        .values(created_at=datetime.now(UTC) - timedelta(hours=30)))  # fmt: skip
        old_key = (await s.get(VisitImage, uuid.UUID(old))).storage_key  # type: ignore[union-attr]
        await s.commit()

    async with db.get_sessionmaker()() as s:
        removed = await cleanup_unattached(s, get_storage(get_settings()), 24)
    assert removed == 1
    async with db.get_sessionmaker()() as s:
        remaining = {str(i) for i in (await s.execute(select(VisitImage.id))).scalars()}
    assert old not in remaining and fresh in remaining
    assert len(remaining) == 3  # 2 attached + the fresh one
    assert await get_storage(get_settings()).head(old_key) is None
    assert "image.deleted_unattached" in await _actions()


async def test_weak_gps_limit_comes_from_the_settings(
    client: AsyncClient, sales: str, vision: Vision
) -> None:
    async with db.get_sessionmaker()() as s:
        s.add(AppSetting(key="location", value={"weak_accuracy_m": 100}))
        await s.commit()
    try:
        body = await _ready(client, sales)
        body["gps_accuracy_m"] = 85.0  # weak by default (50 m), fine with the admin's 100 m
        out = (await _register(client, sales, body)).json()
        assert "gps_weak" not in out["flags"]
    finally:
        async with db.get_sessionmaker()() as s:
            await s.execute(delete(AppSetting).where(AppSetting.key == "location"))
            await s.commit()
