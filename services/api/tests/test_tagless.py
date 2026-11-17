"""Tag-less fallbacks: typing the printed tag code (E10-5) and registering without a working tag,
then fitting one later (E10-6). Real PostgreSQL + storage, scripted vision."""

import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core import db
from app.core.security import hash_token
from app.models import Alert, Asset, AuditLog, NfcTag, Visit
from app.models.enums import AlertType, Role, TagStatus
from app.modules.tags.service import normalise_code
from tests import test_registrations as registrations
from tests.conftest import bearer, login
from tests.test_registrations import PUNE, Vision, _ready, _register, _tag

pytestmark = pytest.mark.usefixtures("storage_ready")
# The registration tests' fixtures (scripted vision service, a signed-in sales user).
vision = registrations.vision
sales = registrations.sales


async def _code(token: str) -> str:
    async with db.get_sessionmaker()() as s:
        tag = (
            await s.execute(select(NfcTag).where(NfcTag.token_hash == hash_token(token)))
        ).scalar_one()
        return tag.code


async def _audit(action: str) -> list[dict[str, Any]]:
    async with db.get_sessionmaker()() as s:
        rows = await s.execute(select(AuditLog.after).where(AuditLog.action == action))
        return [r or {} for r in rows.scalars()]


async def _alerts(asset_id: str) -> list[Alert]:
    async with db.get_sessionmaker()() as s:
        rows = await s.execute(select(Alert).where(Alert.asset_id == uuid.UUID(asset_id)))
        return list(rows.scalars())


def _typed(code: str) -> str:
    """How someone might type a printed code: lower case, a space, no leading zeros."""
    return "tg " + str(int(code.removeprefix("TG-")))


@pytest.mark.parametrize(
    ("typed", "canonical"),
    [("TG-0012", "TG-0012"), ("tg 12", "TG-0012"), ("TG12", "TG-0012"), ("12", "TG-0012"),
     (" tg-00012 ", "TG-0012"), ("TG-12345", "TG-12345"), ("TG", None), ("TG-12A", None),
     ("", None)],
)  # fmt: skip
def test_typed_codes_are_normalised(typed: str, canonical: str | None) -> None:
    assert normalise_code(typed) == canonical


# ---------------------------------------------------------------- lookup by code (E10-5)


async def test_lookup_by_code_answers_like_a_tap(client: AsyncClient, sales: str) -> None:
    code = await _code(await _tag())
    resp = await client.post(
        "/api/v1/tags/lookup", json={"code": _typed(code)}, headers=bearer(sales)
    )
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert out["tag"]["code"] == code and out["outcome"] == "ready_to_register"
    assert {"code": code, "outcome": "ready_to_register", "role": "SALES", "via": "code"} in (
        await _audit("tag.resolved")
    )


async def test_lookup_reports_unknown_revoked_and_malformed_codes(
    client: AsyncClient, sales: str
) -> None:
    unknown = await client.post(
        "/api/v1/tags/lookup", json={"code": "TG-999999"}, headers=bearer(sales)
    )
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == "tag_not_found"
    assert "TG-999999" in unknown.json()["error"]["message"]
    assert await _audit("tag.lookup_unknown") == [{"role": "SALES"}]

    revoked = await _code(await _tag(TagStatus.REVOKED))
    out = await client.post("/api/v1/tags/lookup", json={"code": revoked}, headers=bearer(sales))
    assert out.json()["outcome"] == "tag_revoked"

    for bad in ("TG-!!", "x" * 17, ""):
        resp = await client.post("/api/v1/tags/lookup", json={"code": bad}, headers=bearer(sales))
        assert resp.status_code == 422
    # Valid characters but not a code: not found, never a crash.
    words = await client.post("/api/v1/tags/lookup", json={"code": "TG-AB"}, headers=bearer(sales))
    assert words.status_code == 404
    assert "that code" in words.json()["error"]["message"]


async def test_lookup_needs_sign_in(client: AsyncClient) -> None:
    assert (await client.post("/api/v1/tags/lookup", json={"code": "TG-1"})).status_code == 401


# ---------------------------------------------------------------- registration by code (E10-5)


async def test_registration_by_typed_code_is_reviewed(
    client: AsyncClient, sales: str, vision: Vision, make_user
) -> None:
    body = await _ready(client, sales)
    token = body.pop("tag_token")
    code = await _code(token)
    body |= {"entry_method": "TAG_CODE", "tag_code": _typed(code)}
    resp = await _register(client, sales, body)
    assert resp.status_code == 201, resp.text
    out = resp.json()
    assert out["tag"] == {"id": out["tag"]["id"], "code": code, "status": "ACTIVE"}
    assert out["entry_method"] == "TAG_CODE" and "tag_code_entry" in out["flags"]

    async with db.get_sessionmaker()() as s:
        visit = await s.get(Visit, uuid.UUID(out["visit_id"]))
    assert visit is not None and visit.entry_method.value == "TAG_CODE"
    assert visit.tag_id is not None
    alerts = await _alerts(out["asset"]["id"])
    assert [a.type for a in alerts] == [AlertType.TAG_REPLACEMENT]
    assert "printed code was typed" in alerts[0].message
    assert {"type": "REGISTRATION", "asset_id": out["asset"]["id"], "entry_method": "TAG_CODE"} in (
        await _audit("visit.created")
    )

    # The tag itself still works afterwards: an engineer's tap opens the console.
    engineer = await login(client, await make_user(Role.ENGINEER))
    tap = await client.post("/api/v1/tags/resolve", json={"token": token}, headers=bearer(engineer))
    assert tap.json()["outcome"] == "ready_to_verify"


async def test_registration_by_code_needs_an_unassigned_known_tag(
    client: AsyncClient, sales: str, vision: Vision
) -> None:
    first = await _ready(client, sales)
    code = await _code(first["tag_token"])
    assert (await _register(client, sales, first)).status_code == 201

    again = await _ready(client, sales)
    del again["tag_token"]
    again |= {"entry_method": "TAG_CODE", "tag_code": code, "serial_number": "77777"}
    resp = await _register(client, sales, again)
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "invalid_tag_state"

    again |= {"submission_id": str(uuid.uuid4()), "tag_code": "TG-999999"}
    resp = await _register(client, sales, again)
    assert resp.status_code == 404 and resp.json()["error"]["code"] == "tag_not_found"


@pytest.mark.parametrize(
    "fields",
    [
        {"entry_method": "TAG_CODE"},  # no code
        {"entry_method": "TAG_CODE", "tag_code": "TG-1", "keep_token": True},  # two ways
        {"entry_method": "MANUAL", "keep_token": True},  # no reason, and a tag
        {"entry_method": "MANUAL", "manual_reason": "x"},  # reason too short
        {"entry_method": "NFC", "manual_reason": "Tag missing", "keep_token": True},
        {"entry_method": "LABEL_SCAN", "keep_token": True},  # not a registration method
    ],
)
async def test_registration_needs_exactly_one_identification(
    client: AsyncClient, sales: str, vision: Vision, fields: dict[str, Any]
) -> None:
    body = await _ready(client, sales)
    if not fields.pop("keep_token", False):
        del body["tag_token"]
    resp = await _register(client, sales, {**body, **fields})
    assert resp.status_code == 422, resp.text


# ---------------------------------------------------------------- without a tag (E10-6)


async def _register_without_tag(client: AsyncClient, sales: str) -> dict[str, Any]:
    body = await _ready(client, sales)
    del body["tag_token"]
    body |= {"entry_method": "MANUAL", "manual_reason": "  Tag   missing "}
    resp = await _register(client, sales, body)
    assert resp.status_code == 201, resp.text
    again = await _register(client, sales, body)  # a retried submit returns the first result
    assert again.status_code == 201 and again.json() == resp.json()
    out: dict[str, Any] = resp.json()
    return out


async def test_registration_without_a_tag_waits_for_one(
    client: AsyncClient, sales: str, vision: Vision, make_user
) -> None:
    out = await _register_without_tag(client, sales)
    assert out["tag"] is None and out["entry_method"] == "MANUAL"
    assert "registered_without_tag" in out["flags"]
    assert out["asset"]["status"] == "PENDING_VERIFICATION"

    async with db.get_sessionmaker()() as s:
        visit = await s.get(Visit, uuid.UUID(out["visit_id"]))
    assert visit is not None and visit.tag_id is None and visit.manual_reason == "Tag missing"
    alerts = await _alerts(out["asset"]["id"])
    assert [a.type for a in alerts] == [AlertType.TAG_REPLACEMENT]
    assert "Fit a tag" in alerts[0].message
    assert "tag.assigned" not in [a.get("via") for a in await _audit("tag.assigned")]

    # The dashboard lists it under "tag to be fitted".
    admin = await login(client, await make_user(Role.ADMIN))
    waiting = await client.get("/api/v1/assets", params={"tagged": "false"}, headers=bearer(admin))
    assert [r["id"] for r in waiting.json()["items"]] == [out["asset"]["id"]]
    tagged = await client.get("/api/v1/assets", params={"tagged": "true"}, headers=bearer(admin))
    assert tagged.json()["items"] == []
    export = await client.get(
        "/api/v1/exports/consoles.csv", params={"tagged": "false"}, headers=bearer(admin)
    )
    assert export.status_code == 200 and out["asset"]["serial_number"] in export.text


async def test_field_staff_fit_a_tag_to_a_console_without_one(
    client: AsyncClient, sales: str, vision: Vision, make_user
) -> None:
    out = await _register_without_tag(client, sales)
    asset_id = out["asset"]["id"]
    engineer = await login(client, await make_user(Role.ENGINEER))
    where = {"lat": PUNE[0], "lng": PUNE[1]}

    listed = await client.get("/api/v1/consoles/untagged", params=where, headers=bearer(engineer))
    assert listed.status_code == 200
    assert [c["id"] for c in listed.json()["items"]] == [asset_id]

    token = await _tag()
    fit = await client.post(
        "/api/v1/tags/fit", json={"token": token, "asset_id": asset_id}, headers=bearer(engineer)
    )
    assert fit.status_code == 200, fit.text
    assert fit.json()["status"] == "ACTIVE" and fit.json()["asset"]["id"] == asset_id
    assert any(a.get("via") == "field" for a in await _audit("tag.assigned"))

    # Now it has a tag: not listed any more, and a second tag can't be fitted.
    listed = await client.get("/api/v1/consoles/untagged", params=where, headers=bearer(sales))
    assert listed.json()["items"] == []
    second = await client.post(
        "/api/v1/tags/fit", json={"token": await _tag(), "asset_id": asset_id},
        headers=bearer(sales),
    )  # fmt: skip
    assert second.status_code == 409 and second.json()["error"]["code"] == "asset_has_active_tag"
    used = await client.post(
        "/api/v1/tags/fit", json={"token": token, "asset_id": asset_id}, headers=bearer(sales)
    )
    assert used.status_code == 409 and used.json()["error"]["code"] == "invalid_tag_state"
    async with db.get_sessionmaker()() as s:
        asset = await s.get(Asset, uuid.UUID(asset_id))
    assert asset is not None


async def test_fitting_rejects_unknown_tags_missing_consoles_and_other_roles(
    client: AsyncClient, sales: str, make_user
) -> None:
    unknown = await client.post(
        "/api/v1/tags/fit", json={"token": "A" * 22, "asset_id": str(uuid.uuid4())},
        headers=bearer(sales),
    )  # fmt: skip
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == "tag_not_found"
    missing = await client.post(
        "/api/v1/tags/fit", json={"token": await _tag(), "asset_id": str(uuid.uuid4())},
        headers=bearer(sales),
    )  # fmt: skip
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "asset_not_found"

    for role in (Role.ADMIN, Role.VIEWER):
        other = await login(client, await make_user(role))
        resp = await client.post(
            "/api/v1/tags/fit", json={"token": await _tag(), "asset_id": str(uuid.uuid4())},
            headers=bearer(other),
        )  # fmt: skip
        assert resp.status_code == 403
        listed = await client.get(
            "/api/v1/consoles/untagged", params={"lat": 1, "lng": 1}, headers=bearer(other)
        )
        assert listed.status_code == 403
