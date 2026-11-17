"""Verification visits (E9-1) with the validation engine, on real PostgreSQL + storage."""

import asyncio
import hashlib
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select, text

from app.core import db
from app.core.config import get_settings
from app.core.deps import _vision
from app.core.security import hash_token, new_tag_token
from app.core.vision import VisionClient
from app.models import Alert, Asset, AuditLog, Hospital, NfcTag, Visit, VisitImage
from app.models.enums import AlertType, AssetStatus, Condition, Role, TagStatus
from app.modules.tags import service as tag_service
from tests.conftest import bearer, login
from tests.test_registrations import reading

pytestmark = pytest.mark.usefixtures("storage_ready")
BASE = (18.5204, 73.8567)
M_PER_DEG_LAT = 111_194.9


class Vision:
    """Scripted quality checks and label readings (the vision service is tested separately)."""

    blur = 250.0
    label_serial: str | None = "53941"
    label_calls = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/label":
            self.label_calls += 1
            data = reading(serial=self.label_serial or "")
            if self.label_serial is None:
                data["serial"] = {"value": None, "source": None, "barcode": None, "ocr": None,
                                  "match": None, "confidence": 0.0}  # fmt: skip
            return httpx.Response(200, json=data)
        body = request.content
        digest = hashlib.sha256(body).hexdigest()
        return httpx.Response(200, json={
            "sha256": digest, "size_bytes": len(body), "format": "JPEG", "width": 1204,
            "height": 1600, "blur_score": self.blur, "brightness": 130.0, "phash": digest[:16],
            "exif_taken_at": None,
        })  # fmt: skip


@pytest.fixture
def vision(app) -> Iterator[Vision]:  # type: ignore[no-untyped-def]
    fake = Vision()
    client = VisionClient(get_settings(), transport=httpx.MockTransport(fake.handler))
    app.dependency_overrides[_vision] = lambda: client
    yield fake
    app.dependency_overrides.pop(_vision, None)


@pytest.fixture
async def engineer(client: AsyncClient, make_user) -> str:  # type: ignore[no-untyped-def]
    return await login(client, await make_user(Role.ENGINEER))


async def _console(
    tag_status: TagStatus = TagStatus.ACTIVE,
    asset_status: AssetStatus = AssetStatus.PENDING_VERIFICATION,
) -> tuple[str, uuid.UUID]:
    """A registered console (baseline in Pune, floor 2 / Cath Lab 1) with its tag token."""
    token = new_tag_token()
    async with db.get_sessionmaker()() as s:
        hospital = Hospital(name=f"Ruby {uuid.uuid4().hex[:6]}", city="Pune")
        asset = Asset(serial_number=f"SN{uuid.uuid4().hex[:8].upper()}", ref_number="825D",
                      status=asset_status, hospital=hospital, baseline_lat=BASE[0],
                      baseline_lng=BASE[1], floor="2", room="Cath Lab 1",
                      exact_location="Left of the door", condition=Condition.GOOD)  # fmt: skip
        s.add_all([hospital, asset])
        await s.flush()
        number = (await s.execute(text("SELECT nextval('nfc_tag_code_seq')"))).scalar_one()
        s.add(NfcTag(code=tag_service.format_code(number), token_hash=hash_token(token),
                     status=tag_status, asset_id=asset.id if tag_status != TagStatus.UNASSIGNED else None))  # fmt: skip
        await s.commit()
        return token, asset.id


async def _photo(
    client: AsyncClient, token: str, data: bytes | None = None, kind: str = "VISIT_PHOTO"
) -> str:
    data = data or b"\xff\xd8\xff\xe0" + uuid.uuid4().hex.encode() * 40 + b"\xff\xd9"
    slot = (await client.post("/api/v1/uploads", headers=bearer(token),
            json={"kind": kind, "content_type": "image/jpeg", "size_bytes": len(data)})).json()  # fmt: skip
    async with httpx.AsyncClient() as raw:
        await raw.put(f"{get_settings().s3_endpoint_url}{slot['upload_url']}", content=data,
                      headers=slot["headers"])  # fmt: skip
    done = await client.post("/api/v1/uploads/complete", json={"ticket": slot["ticket"]},
                             headers=bearer(token))  # fmt: skip
    return str(done.json()["id"])


def _body(tag_token: str, photo_id: str, metres_north: float = 0, **changes: Any) -> dict[str, Any]:
    body = {
        "submission_id": str(uuid.uuid4()),
        "tag_token": tag_token,
        "photo_image_id": photo_id,
        "floor": "2",
        "room": "Cath Lab 1",
        "exact_location": "Left of the door",
        "condition": "GOOD",
        "lat": BASE[0] + metres_north / M_PER_DEG_LAT,
        "lng": BASE[1],
        "gps_accuracy_m": 8.0,
        "captured_at": datetime.now(UTC).isoformat(),
    }
    return {**body, **changes}


async def _visit(client: AsyncClient, token: str, body: dict[str, Any]) -> httpx.Response:
    return await client.post("/api/v1/visits", json=body, headers=bearer(token))


async def _asset(asset_id: uuid.UUID) -> Asset:
    async with db.get_sessionmaker()() as s:
        asset = await s.get(Asset, asset_id)
        assert asset is not None
        return asset


async def test_on_site_visit_verifies_the_console(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    tag, asset_id = await _console()
    photo = await _photo(client, engineer)
    resp = await _visit(client, engineer, _body(tag, photo, metres_north=20))
    assert resp.status_code == 201, resp.text
    out = resp.json()
    assert out["outcome"] == "VERIFIED"
    assert out["distance_m"] == pytest.approx(20, abs=0.5)
    assert all(r["result"] == "pass" for r in out["results"])
    assert out["asset"]["status"] == "VERIFIED" and out["asset"]["last_verified_at"]

    asset = await _asset(asset_id)
    assert asset.status == AssetStatus.VERIFIED and asset.last_visit_at is not None
    async with db.get_sessionmaker()() as s:
        visit = await s.get(Visit, uuid.UUID(out["visit_id"]))
        image = await s.get(VisitImage, uuid.UUID(photo))
        actions = (await s.execute(select(AuditLog.action))).scalars().all()
    assert visit is not None and visit.type.value == "VERIFICATION"
    assert visit.validation["outcome"] == "VERIFIED" and len(visit.validation["rules"]) == 9
    assert image is not None and image.visit_id == visit.id  # photo attached
    assert "visit.created" in actions and "asset.status_changed" in actions


async def test_visit_far_away_is_an_exception(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    tag, asset_id = await _console()
    out = (await _visit(client, engineer, _body(tag, await _photo(client, engineer), 2000))).json()
    assert out["outcome"] == "EXCEPTION"
    geo = next(r for r in out["results"] if r["rule"] == "geo_fence")
    assert geo["result"] == "fail"
    assert (
        geo["message"] == "You are 2.0 km from where this console was registered (allowed 100 m)."
    )
    asset = await _asset(asset_id)
    assert asset.status == AssetStatus.EXCEPTION and asset.last_verified_at is None


async def test_floor_change_needs_review_and_master_data_stays(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    tag, asset_id = await _console()
    body = _body(tag, await _photo(client, engineer), floor="3")
    out = (await _visit(client, engineer, body)).json()
    assert out["outcome"] == "NEEDS_REVIEW"
    change = next(r for r in out["results"] if r["rule"] == "location_change")
    assert "Floor changed from 2 to 3" in change["message"]
    asset = await _asset(asset_id)
    assert asset.floor == "2"  # unchanged until an admin accepts it
    assert asset.status == AssetStatus.NEEDS_REVIEW


async def test_verified_visit_updates_the_exact_location_text(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    tag, asset_id = await _console()
    body = _body(tag, await _photo(client, engineer), exact_location="Behind the C-arm")
    assert (await _visit(client, engineer, body)).json()["outcome"] == "VERIFIED"
    assert (await _asset(asset_id)).exact_location == "Behind the C-arm"
    async with db.get_sessionmaker()() as s:
        entry = (
            await s.execute(select(AuditLog).where(AuditLog.action == "asset.updated"))
        ).scalar_one()
    assert entry.before == {"exact_location": "Left of the door"}


async def test_reused_photo_is_an_exception(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    tag, _ = await _console()
    data = b"\xff\xd8\xff\xe0" + b"same-photo" * 40 + b"\xff\xd9"
    await _photo(client, engineer, data)  # uploaded once before
    out = (await _visit(client, engineer, _body(tag, await _photo(client, engineer, data)))).json()
    assert out["outcome"] == "EXCEPTION"
    assert next(r for r in out["results"] if r["rule"] == "photo_reused")["result"] == "fail"


async def test_blurry_photo_and_damage_need_review(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    tag, _ = await _console()
    vision.blur = 20.0
    body = _body(
        tag, await _photo(client, engineer), condition="DAMAGED", observations="Cracked screen"
    )
    out = (await _visit(client, engineer, body)).json()
    assert out["outcome"] == "NEEDS_REVIEW"
    problems = {r["rule"]: r["message"] for r in out["results"] if r["result"] != "pass"}
    assert problems == {
        "photo_quality": "The photo is blurry.",
        "condition": "You reported that the console is damaged.",
    }


async def test_resubmission_returns_the_first_result(
    client: AsyncClient, engineer: str, vision: Vision, make_user
) -> None:
    tag, _ = await _console()
    body = _body(tag, await _photo(client, engineer))
    first = await _visit(client, engineer, body)
    again = await _visit(client, engineer, body)
    assert again.status_code == 201 and again.json() == first.json()
    async with db.get_sessionmaker()() as s:
        assert (await s.execute(text("select count(*) from visits"))).scalar_one() == 1
    other = await login(client, await make_user(Role.ENGINEER))
    assert (await _visit(client, other, body)).json()["error"]["code"] == "submission_conflict"


async def test_concurrent_duplicate_submissions_store_one_visit(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    tag, _ = await _console()
    body = _body(tag, await _photo(client, engineer))
    results = await asyncio.gather(*[_visit(client, engineer, body) for _ in range(3)])
    assert all(r.status_code == 201 for r in results)
    assert len({r.json()["visit_id"] for r in results}) == 1


@pytest.mark.parametrize(
    ("tag_status", "asset_status", "code"),
    [
        (TagStatus.UNASSIGNED, AssetStatus.PENDING_VERIFICATION, "invalid_tag_state"),
        (TagStatus.REVOKED, AssetStatus.VERIFIED, "invalid_tag_state"),
        (TagStatus.ACTIVE, AssetStatus.RETIRED, "asset_retired"),
    ],
)
async def test_tag_and_console_must_be_usable(  # type: ignore[no-untyped-def]
    client: AsyncClient, engineer: str, vision: Vision, tag_status, asset_status, code
) -> None:
    tag, _ = await _console(tag_status, asset_status)
    resp = await _visit(client, engineer, _body(tag, await _photo(client, engineer)))
    assert resp.status_code == 409 and resp.json()["error"]["code"] == code


async def test_photo_must_be_own_fresh_visit_photo(
    client: AsyncClient, engineer: str, vision: Vision, make_user
) -> None:
    tag, _ = await _console()
    other = await login(client, await make_user(Role.ENGINEER))
    theirs = await _visit(client, engineer, _body(tag, await _photo(client, other)))
    assert theirs.json()["error"]["code"] == "image_not_found"
    label = await _visit(
        client, engineer, _body(tag, await _photo(client, engineer, kind="LABEL_PHOTO"))
    )
    assert label.status_code == 422
    unknown = await _visit(client, engineer, _body(new_tag_token(), await _photo(client, engineer)))
    assert unknown.json()["error"]["code"] == "tag_not_found"


@pytest.mark.parametrize("role", [Role.SALES, Role.ADMIN, Role.VIEWER])
async def test_only_engineers_verify(client: AsyncClient, make_user, role: Role) -> None:
    token = await login(client, await make_user(role))
    assert (await client.post("/api/v1/visits", json={}, headers=bearer(token))).status_code == 403


async def test_tag_resolve_includes_condition_for_prefill(
    client: AsyncClient, engineer: str
) -> None:
    tag, _ = await _console()
    tap = await client.post("/api/v1/tags/resolve", json={"token": tag}, headers=bearer(engineer))
    assert tap.json()["asset"]["condition"] == "GOOD"
    assert tap.json()["asset"]["exact_location"] == "Left of the door"


# ---------------------------------------------------------------- fallback identification (E10)


async def _set_serial(asset_id: uuid.UUID, serial: str) -> None:
    async with db.get_sessionmaker()() as s:
        asset = await s.get(Asset, asset_id)
        assert asset is not None
        asset.serial_number = serial
        await s.commit()


def _fallback(asset_id: uuid.UUID, photo_id: str, method: str, **extra: Any) -> dict[str, Any]:
    body = _body("x" * 16, photo_id, entry_method=method, asset_id=str(asset_id), **extra)
    body.pop("tag_token")
    return body


async def _unique_serial(asset_id: uuid.UUID) -> str:
    serial = f"LS{uuid.uuid4().hex[:8].upper()}"
    await _set_serial(asset_id, serial)
    return serial


async def test_label_scan_with_a_matching_serial_needs_review_for_the_tag(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    _, asset_id = await _console()
    vision.label_serial = await _unique_serial(asset_id)
    label = await _photo(client, engineer, kind="LABEL_PHOTO")
    body = _fallback(asset_id, await _photo(client, engineer), "LABEL_SCAN", label_image_id=label)
    resp = await _visit(client, engineer, body)
    assert resp.status_code == 201, resp.text
    out = resp.json()
    assert out["outcome"] == "NEEDS_REVIEW" and out["entry_method"] == "LABEL_SCAN"
    assert out["tag_code"].startswith("TG-")  # the console's tag, shown for reference
    problems = {r["rule"]: r["message"] for r in out["results"] if r["result"] != "pass"}
    assert problems == {
        "entry_method": "The console was identified from its label because the NFC tag wasn't "
        "used. The tag may need replacing."
    }
    async with db.get_sessionmaker()() as s:
        visit = await s.get(Visit, uuid.UUID(out["visit_id"]))
        image = await s.get(VisitImage, uuid.UUID(label))
        entry = (
            await s.execute(select(AuditLog).where(AuditLog.action == "visit.created"))
        ).scalar_one()
    assert visit is not None and visit.tag_id is None  # the tag itself wasn't used
    assert visit.entry_method.value == "LABEL_SCAN" and visit.serial_match is True
    assert image is not None and image.visit_id == visit.id  # label photo kept as evidence
    assert entry.after is not None and entry.after["entry_method"] == "LABEL_SCAN"


async def test_label_scan_reads_the_label_only_once(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    _, asset_id = await _console()
    vision.label_serial = await _unique_serial(asset_id)
    label = await _photo(client, engineer, kind="LABEL_PHOTO")
    found = await client.post("/api/v1/consoles/identify", json={"image_id": label},
                              headers=bearer(engineer))  # fmt: skip
    assert found.json()["console"]["id"] == str(asset_id)
    body = _fallback(asset_id, await _photo(client, engineer), "LABEL_SCAN", label_image_id=label)
    assert (await _visit(client, engineer, body)).status_code == 201
    assert vision.label_calls == 1  # the identify reading is reused by the visit


async def test_label_of_another_console_is_an_exception(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    _, asset_id = await _console()
    vision.label_serial = "OTHER123"
    label = await _photo(client, engineer, kind="LABEL_PHOTO")
    body = _fallback(asset_id, await _photo(client, engineer), "LABEL_SCAN", label_image_id=label)
    out = (await _visit(client, engineer, body)).json()
    assert out["outcome"] == "EXCEPTION"
    rule = next(r for r in out["results"] if r["rule"] == "entry_method")
    assert rule["message"] == "The label photo shows serial OTHER123, which is not this console."
    assert (await _asset(asset_id)).status == AssetStatus.EXCEPTION


async def test_unreadable_label_needs_review(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    _, asset_id = await _console()
    vision.label_serial = None
    label = await _photo(client, engineer, kind="LABEL_PHOTO")
    body = _fallback(asset_id, await _photo(client, engineer), "LABEL_SCAN", label_image_id=label)
    out = (await _visit(client, engineer, body)).json()
    assert out["outcome"] == "NEEDS_REVIEW"
    rule = next(r for r in out["results"] if r["rule"] == "entry_method")
    assert "couldn't be confirmed" in rule["message"]


async def test_nearby_pick_needs_review_and_repeats_are_exceptions(
    client: AsyncClient, engineer: str, vision: Vision, make_user
) -> None:
    _, first = await _console()
    _, second = await _console()
    body = _fallback(first, await _photo(client, engineer), "MANUAL",
                     manual_reason="  Tag   damaged ")  # fmt: skip
    out = (await _visit(client, engineer, body)).json()
    assert out["outcome"] == "NEEDS_REVIEW" and out["entry_method"] == "MANUAL"
    rule = next(r for r in out["results"] if r["rule"] == "entry_method")
    assert rule["message"] == (
        "The console was chosen from the nearby list (Tag damaged). An administrator will "
        "confirm it."
    )
    async with db.get_sessionmaker()() as s:
        visit = await s.get(Visit, uuid.UUID(out["visit_id"]))
    assert visit is not None and visit.manual_reason == "Tag damaged" and visit.tag_id is None

    # Second nearby pick by the same engineer within 7 days (another console): exception.
    again = _fallback(second, await _photo(client, engineer), "MANUAL", manual_reason="Tag missing")
    out = (await _visit(client, engineer, again)).json()
    assert out["outcome"] == "EXCEPTION"
    rule = next(r for r in out["results"] if r["rule"] == "manual_entries")
    assert rule["message"] == "You have chosen 2 consoles from the nearby list in the last 7 days."

    # Another engineer picking the first console again: the console's own count trips.
    other = await login(client, await make_user(Role.ENGINEER))
    third = _fallback(first, await _photo(client, other), "MANUAL", manual_reason="Tag missing")
    out = (await _visit(client, other, third)).json()
    rule = next(r for r in out["results"] if r["rule"] == "manual_entries")
    assert rule["result"] == "fail"
    assert "This console has been chosen from the nearby list 2 times" in rule["message"]


@pytest.mark.parametrize(
    "change",
    [
        {"entry_method": "NFC", "asset_id": str(uuid.uuid4())},  # tag plus console id
        {"entry_method": "MANUAL"},  # manual without console or reason
        {"entry_method": "LABEL_SCAN", "asset_id": str(uuid.uuid4())},  # no label photo
        {"entry_method": "MANUAL", "asset_id": str(uuid.uuid4()), "manual_reason": "x"},
        {"entry_method": "TAG_CODE"},  # no code
        {"entry_method": "TAG_CODE", "tag_code": "TG-1", "asset_id": str(uuid.uuid4())},
    ],
)
async def test_exactly_one_identification(
    client: AsyncClient, engineer: str, vision: Vision, change: dict[str, Any]
) -> None:
    tag, _ = await _console()
    body = _body(tag, await _photo(client, engineer), **change)
    if change["entry_method"] != "NFC":
        body.pop("tag_token")
    resp = await _visit(client, engineer, body)
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "validation_error"


async def test_fallback_console_must_exist_and_be_in_service(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    missing = _fallback(uuid.uuid4(), await _photo(client, engineer), "MANUAL",
                        manual_reason="Tag missing")  # fmt: skip
    assert (await _visit(client, engineer, missing)).json()["error"]["code"] == "asset_not_found"
    _, retired = await _console(asset_status=AssetStatus.RETIRED)
    body = _fallback(retired, await _photo(client, engineer), "MANUAL", manual_reason="Tag missing")
    assert (await _visit(client, engineer, body)).json()["error"]["code"] == "asset_retired"


# ---------------------------------------------------------------- typed tag code (E10-5)


async def _tag_code(token: str) -> str:
    async with db.get_sessionmaker()() as s:
        return (
            await s.execute(select(NfcTag.code).where(NfcTag.token_hash == hash_token(token)))
        ).scalar_one()


async def test_typed_tag_code_needs_review_for_the_tag(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    token, asset_id = await _console()
    code = await _tag_code(token)
    body = _body(token, await _photo(client, engineer), entry_method="TAG_CODE",
                 tag_code=code.lower())  # fmt: skip
    body.pop("tag_token")
    resp = await _visit(client, engineer, body)
    assert resp.status_code == 201, resp.text
    out = resp.json()
    assert out["outcome"] == "NEEDS_REVIEW" and out["entry_method"] == "TAG_CODE"
    assert out["tag_code"] == code
    rule = next(r for r in out["results"] if r["rule"] == "entry_method")
    assert rule["result"] == "warn" and "code was typed" in rule["message"]
    async with db.get_sessionmaker()() as s:
        visit = await s.get(Visit, uuid.UUID(out["visit_id"]))
        alerts = (await s.execute(select(Alert).where(Alert.asset_id == asset_id))).scalars().all()
    assert visit is not None and visit.tag_id is not None
    assert [a.type for a in alerts] == [AlertType.TAG_REPLACEMENT]
    assert (await _asset(asset_id)).status == AssetStatus.NEEDS_REVIEW


async def test_typed_tag_code_must_be_an_active_known_tag(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    token, _ = await _console(TagStatus.UNASSIGNED)
    body = _body(token, await _photo(client, engineer), entry_method="TAG_CODE",
                 tag_code=await _tag_code(token))  # fmt: skip
    body.pop("tag_token")
    resp = await _visit(client, engineer, body)
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "invalid_tag_state"

    body |= {"submission_id": str(uuid.uuid4()), "tag_code": "TG-999999"}
    resp = await _visit(client, engineer, body)
    assert resp.status_code == 404 and resp.json()["error"]["code"] == "tag_not_found"
