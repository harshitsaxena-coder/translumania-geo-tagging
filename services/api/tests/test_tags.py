"""NFC tags. Token secrecy is checked explicitly: plaintext tokens must exist only in the one
batch-creation response, never in the database, logs or audit entries."""

import asyncio
import hashlib
import io
import json
import re
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text

from app.core import db
from app.core.config import get_settings
from app.core.security import hash_token, new_tag_token
from app.models import Asset, AuditLog, Hospital, NfcTag
from app.models.enums import AssetStatus, Role, TagStatus
from app.modules.tags import service as tag_service
from tests.conftest import bearer, login

BATCHES = "/api/v1/tags/batches"
TOKEN = re.compile(r"^[A-Za-z0-9_-]{22}$")
CODE = re.compile(r"^TG-\d{4,}$")


@pytest.fixture
async def admin_token(client: AsyncClient, make_user) -> str:  # type: ignore[no-untyped-def]
    return await login(client, await make_user(Role.ADMIN))


def _token(url: str) -> str:
    base = get_settings().tag_base_url
    assert url.startswith(f"{base}/t/")
    return url.rsplit("/", 1)[1]


async def _audit_dump() -> str:
    async with db.get_sessionmaker()() as s:
        rows = (await s.execute(select(AuditLog))).scalars().all()
    return json.dumps(
        [[r.action, r.entity_type, r.entity_id, r.before, r.after] for r in rows], default=str
    )


async def test_admin_creates_a_batch_of_unassigned_tags(
    client: AsyncClient, admin_token: str
) -> None:
    resp = await client.post(BATCHES, json={"count": 5}, headers=bearer(admin_token))
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["count"] == 5 and len(body["tags"]) == 5
    assert body["test_tags"] is True  # test environment: never install these on consoles
    assert body["tag_base_url"] == get_settings().tag_base_url

    codes = [t["code"] for t in body["tags"]]
    assert all(CODE.match(c) for c in codes)
    numbers = [int(c[3:]) for c in codes]
    assert numbers == list(range(numbers[0], numbers[0] + 5))  # consecutive labels
    assert (body["first_code"], body["last_code"]) == (codes[0], codes[-1])

    tokens = [_token(t["url"]) for t in body["tags"]]
    assert all(TOKEN.match(t) for t in tokens)
    assert len(set(tokens)) == 5

    async with db.get_sessionmaker()() as s:
        tags = (await s.execute(select(NfcTag).order_by(NfcTag.code))).scalars().all()
    assert [t.status for t in tags] == [TagStatus.UNASSIGNED] * 5
    by_code = {t.code: t for t in tags}
    for item, token in zip(body["tags"], tokens, strict=True):
        stored = by_code[item["code"]]
        assert stored.token_hash == hashlib.sha256(token.encode()).hexdigest()
        assert token not in json.dumps(
            {c.name: getattr(stored, c.name) for c in NfcTag.__table__.columns}, default=str
        )


async def test_tokens_never_reach_logs_audit_or_the_database(
    client: AsyncClient, admin_token: str, captured_logs: io.StringIO
) -> None:
    resp = await client.post(BATCHES, json={"count": 3}, headers=bearer(admin_token))
    assert resp.status_code == 201
    urls = [t["url"] for t in resp.json()["tags"]]
    tokens = [_token(u) for u in urls]

    logs = captured_logs.getvalue()
    assert "tag batch created" in logs  # logging was really captured
    assert "INSERT INTO nfc_tags" in logs  # ...including SQL with its bound parameters
    audit = await _audit_dump()
    assert audit.count("tag.created") == 3
    for secret in [*tokens, *urls]:
        assert secret not in logs
        assert secret not in audit


async def test_batch_size_is_bounded(client: AsyncClient, admin_token: str) -> None:
    for count in (0, 501, -1):
        resp = await client.post(BATCHES, json={"count": count}, headers=bearer(admin_token))
        assert resp.status_code == 422
    assert (await client.post(BATCHES, json={}, headers=bearer(admin_token))).status_code == 422


@pytest.mark.parametrize("role", [Role.SALES, Role.ENGINEER, Role.VIEWER])
async def test_only_admins_create_tags(client: AsyncClient, make_user, role: Role) -> None:
    token = await login(client, await make_user(role))
    resp = await client.post(BATCHES, json={"count": 1}, headers=bearer(token))
    assert resp.status_code == 403
    assert (await client.post(BATCHES, json={"count": 1})).status_code == 401


async def test_concurrent_batches_never_share_codes(client: AsyncClient, admin_token: str) -> None:
    results = await asyncio.gather(
        *[client.post(BATCHES, json={"count": 20}, headers=bearer(admin_token)) for _ in range(3)]
    )
    codes = [t["code"] for r in results for t in r.json()["tags"]]
    assert all(r.status_code == 201 for r in results)
    assert len(codes) == len(set(codes)) == 60


# ---------------------------------------------------------------- resolve (E4-2)

RESOLVE = "/api/v1/tags/resolve"
R, U, A = TagStatus.REVOKED, TagStatus.UNASSIGNED, TagStatus.ACTIVE
LIVE, RETIRED = AssetStatus.VERIFIED, AssetStatus.RETIRED

# (tag status, asset status, role) -> (next_action, outcome): the whole design table.
EXPECTED = {
    (U, None, Role.SALES): ("register", "ready_to_register"),
    (U, None, Role.ENGINEER): ("none", "not_registered"),
    (U, None, Role.ADMIN): ("none", "view_only"),
    (U, None, Role.VIEWER): ("none", "view_only"),
    (A, LIVE, Role.SALES): ("none", "already_registered"),
    (A, LIVE, Role.ENGINEER): ("verify", "ready_to_verify"),
    (A, LIVE, Role.ADMIN): ("none", "view_only"),
    (A, LIVE, Role.VIEWER): ("none", "view_only"),
    (A, RETIRED, Role.SALES): ("none", "asset_retired"),
    (A, RETIRED, Role.ENGINEER): ("none", "asset_retired"),
    (A, RETIRED, Role.ADMIN): ("none", "view_only"),
    (R, LIVE, Role.SALES): ("none", "tag_revoked"),
    (R, LIVE, Role.ENGINEER): ("none", "tag_revoked"),
    (R, None, Role.ADMIN): ("none", "tag_revoked"),
}


@pytest.mark.parametrize(("case", "expected"), EXPECTED.items())
def test_resolve_decision_table(case, expected) -> None:  # type: ignore[no-untyped-def]
    assert tag_service.decide(*case) == expected


async def _make_tag(
    status: TagStatus = TagStatus.UNASSIGNED, asset_status: AssetStatus | None = None
) -> str:
    """Create a tag (optionally bound to a console) directly; returns its plaintext token."""
    token = new_tag_token()
    async with db.get_sessionmaker()() as s:
        asset = None
        if asset_status is not None:
            hospital = Hospital(name=f"Test Hospital {uuid.uuid4().hex[:6]}", city="Pune")
            asset = Asset(
                serial_number=f"SN{uuid.uuid4().hex[:10].upper()}",
                ref_number="825D",
                status=asset_status,
                hospital=hospital,
                floor="2",
                room="Cath Lab 1",
            )
            s.add_all([hospital, asset])
            await s.flush()
        number = (await s.execute(text("SELECT nextval('nfc_tag_code_seq')"))).scalar_one()
        s.add(
            NfcTag(
                code=tag_service.format_code(number),
                token_hash=hash_token(token),
                status=status,
                asset_id=asset.id if asset else None,
            )
        )
        await s.commit()
    return token


async def _resolve(client: AsyncClient, make_user, role: Role, token: str):  # type: ignore[no-untyped-def]
    access = await login(client, await make_user(role))
    return await client.post(RESOLVE, json={"token": token}, headers=bearer(access))


async def test_sales_tapping_a_new_tag_is_sent_to_registration(
    client: AsyncClient, make_user
) -> None:
    resp = await _resolve(client, make_user, Role.SALES, await _make_tag())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["next_action"], body["outcome"]) == ("register", "ready_to_register")
    assert body["tag"]["status"] == "UNASSIGNED" and CODE.match(body["tag"]["code"])
    assert body["asset"] is None and body["message"]


async def test_engineer_tapping_an_active_tag_gets_the_console(
    client: AsyncClient, make_user
) -> None:
    resp = await _resolve(client, make_user, Role.ENGINEER, await _make_tag(TagStatus.ACTIVE, LIVE))
    body = resp.json()
    assert (body["next_action"], body["outcome"]) == ("verify", "ready_to_verify")
    asset = body["asset"]
    assert asset["serial_number"].startswith("SN") and asset["ref_number"] == "825D"
    assert asset["hospital"]["city"] == "Pune" and asset["room"] == "Cath Lab 1"
    assert "registered_by_id" not in asset and "baseline_lat" not in asset  # minimal fields


@pytest.mark.parametrize(
    ("role", "status", "asset_status", "outcome", "shows_asset"),
    [
        (Role.SALES, TagStatus.ACTIVE, LIVE, "already_registered", True),
        (Role.ENGINEER, TagStatus.UNASSIGNED, None, "not_registered", False),
        (Role.ENGINEER, TagStatus.ACTIVE, RETIRED, "asset_retired", False),
        (Role.ENGINEER, TagStatus.REVOKED, LIVE, "tag_revoked", False),
        (Role.ADMIN, TagStatus.ACTIVE, LIVE, "view_only", True),
        (Role.VIEWER, TagStatus.UNASSIGNED, None, "view_only", False),
    ],
)
async def test_other_outcomes(  # type: ignore[no-untyped-def]
    client: AsyncClient, make_user, role, status, asset_status, outcome, shows_asset
) -> None:
    resp = await _resolve(client, make_user, role, await _make_tag(status, asset_status))
    body = resp.json()
    assert resp.status_code == 200
    assert (body["next_action"], body["outcome"]) == ("none", outcome)
    assert (body["asset"] is not None) is shows_asset


async def test_every_resolve_is_audited_without_the_token(
    client: AsyncClient, make_user, captured_logs: io.StringIO
) -> None:
    known = await _make_tag(TagStatus.ACTIVE, LIVE)
    unknown = new_tag_token()
    malformed = "not a token!" + "x" * 20
    access = await login(client, await make_user(Role.ENGINEER))

    ok = await client.post(RESOLVE, json={"token": known}, headers=bearer(access))
    missing = await client.post(RESOLVE, json={"token": unknown}, headers=bearer(access))
    bad = await client.post(RESOLVE, json={"token": malformed}, headers=bearer(access))

    assert ok.status_code == 200
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "tag_not_found"
    assert bad.status_code == 422

    audit = await _audit_dump()
    assert '"tag.resolved"' in audit and '"ready_to_verify"' in audit
    assert '"tag.resolve_unknown"' in audit
    logs = captured_logs.getvalue()
    assert "tag resolved" in logs and "unknown tag token" in logs
    for secret in (known, unknown, malformed):
        assert secret not in logs
        assert secret not in audit
        assert secret not in ok.text + missing.text + bad.text  # never echoed back


async def test_resolve_requires_sign_in(client: AsyncClient) -> None:
    resp = await client.post(RESOLVE, json={"token": await _make_tag()})
    assert resp.status_code == 401


async def test_token_is_never_accepted_in_the_path(client: AsyncClient, make_user) -> None:
    token = await _make_tag()
    access = await login(client, await make_user(Role.SALES))
    resp = await client.get(f"{RESOLVE}/{token}", headers=bearer(access))
    assert resp.status_code in (404, 405)


# ---------------------------------------------------------------- lifecycle (E4-3)

TAGS = "/api/v1/tags"


async def _asset(status: AssetStatus = AssetStatus.VERIFIED) -> uuid.UUID:
    async with db.get_sessionmaker()() as s:
        hospital = Hospital(name=f"Lifecycle Hospital {uuid.uuid4().hex[:6]}", city="Delhi")
        asset = Asset(serial_number=f"SN{uuid.uuid4().hex[:10].upper()}", status=status,
                      hospital=hospital)  # fmt: skip
        s.add_all([hospital, asset])
        await s.commit()
        return asset.id


async def _tag(status: TagStatus = TagStatus.UNASSIGNED, asset_id: uuid.UUID | None = None):  # type: ignore[no-untyped-def]
    async with db.get_sessionmaker()() as s:
        number = (await s.execute(text("SELECT nextval('nfc_tag_code_seq')"))).scalar_one()
        tag = NfcTag(code=tag_service.format_code(number), token_hash=hash_token(new_tag_token()),
                     status=status, asset_id=asset_id)  # fmt: skip
        s.add(tag)
        await s.commit()
        return tag.id


async def _actions(entity_id: uuid.UUID) -> list[str]:
    async with db.get_sessionmaker()() as s:
        rows = await s.execute(
            select(AuditLog.action)
            .where(AuditLog.entity_id == str(entity_id))
            .order_by(AuditLog.id)
        )
        return list(rows.scalars())


async def test_assign_binds_an_unassigned_tag(client: AsyncClient, admin_token: str) -> None:
    asset_id, tag_id = await _asset(), await _tag()
    resp = await client.post(
        f"{TAGS}/{tag_id}/assign", json={"asset_id": str(asset_id)}, headers=bearer(admin_token)
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "ACTIVE" and body["asset"]["id"] == str(asset_id)
    assert body["asset"]["hospital"]["city"] == "Delhi" and body["assigned_at"]
    assert await _actions(tag_id) == ["tag.assigned"]


@pytest.mark.parametrize(
    ("tag_status", "asset_status", "code"),
    [
        (TagStatus.ACTIVE, AssetStatus.VERIFIED, "invalid_tag_state"),
        (TagStatus.REVOKED, AssetStatus.VERIFIED, "invalid_tag_state"),
        (TagStatus.UNASSIGNED, AssetStatus.RETIRED, "asset_retired"),
    ],
)
async def test_assign_refuses_wrong_states(  # type: ignore[no-untyped-def]
    client: AsyncClient, admin_token: str, tag_status, asset_status, code
) -> None:
    asset_id = await _asset(asset_status)
    other = await _asset() if tag_status == TagStatus.ACTIVE else None
    tag_id = await _tag(tag_status, other)
    resp = await client.post(
        f"{TAGS}/{tag_id}/assign", json={"asset_id": str(asset_id)}, headers=bearer(admin_token)
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == code


async def test_console_keeps_a_single_active_tag(client: AsyncClient, admin_token: str) -> None:
    asset_id = await _asset()
    await _tag(TagStatus.ACTIVE, asset_id)
    second = await _tag()
    resp = await client.post(
        f"{TAGS}/{second}/assign", json={"asset_id": str(asset_id)}, headers=bearer(admin_token)
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "asset_has_active_tag"


async def test_concurrent_assigns_to_one_console_allow_only_one(
    client: AsyncClient, admin_token: str
) -> None:
    asset_id = await _asset()
    tag_ids = [await _tag() for _ in range(4)]
    body, headers = {"asset_id": str(asset_id)}, bearer(admin_token)
    results = await asyncio.gather(
        *[client.post(f"{TAGS}/{t}/assign", json=body, headers=headers) for t in tag_ids]
    )
    assert sorted(r.status_code for r in results) == [200, 409, 409, 409]


async def test_assign_unknown_ids_return_404(client: AsyncClient, admin_token: str) -> None:
    missing = "00000000-0000-0000-0000-000000000000"
    resp = await client.post(
        f"{TAGS}/{missing}/assign", json={"asset_id": missing}, headers=bearer(admin_token)
    )
    assert resp.json()["error"]["code"] == "tag_not_found"
    tag_id = await _tag()
    resp = await client.post(
        f"{TAGS}/{tag_id}/assign", json={"asset_id": missing}, headers=bearer(admin_token)
    )
    assert resp.status_code == 404 and resp.json()["error"]["code"] == "asset_not_found"


@pytest.mark.parametrize("start", [TagStatus.UNASSIGNED, TagStatus.ACTIVE])
async def test_revoke_is_final_and_keeps_history(  # type: ignore[no-untyped-def]
    client: AsyncClient, admin_token: str, start
) -> None:
    asset_id = await _asset() if start == TagStatus.ACTIVE else None
    tag_id = await _tag(start, asset_id)
    resp = await client.post(
        f"{TAGS}/{tag_id}/revoke", json={"reason": "Damaged sticker"}, headers=bearer(admin_token)
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "REVOKED" and body["revoke_reason"] == "Damaged sticker"
    assert (body["asset"] is not None) is (start == TagStatus.ACTIVE)  # history kept

    again = await client.post(
        f"{TAGS}/{tag_id}/revoke", json={"reason": "Twice"}, headers=bearer(admin_token)
    )
    assert again.status_code == 409
    reuse = await client.post(
        f"{TAGS}/{tag_id}/assign", json={"asset_id": str(await _asset())},
        headers=bearer(admin_token),
    )  # fmt: skip
    assert reuse.status_code == 409  # never reused
    assert await _actions(tag_id) == ["tag.revoked"]


async def test_revoke_requires_a_reason(client: AsyncClient, admin_token: str) -> None:
    tag_id = await _tag()
    for body in ({}, {"reason": ""}, {"reason": "x" * 301}):
        resp = await client.post(f"{TAGS}/{tag_id}/revoke", json=body, headers=bearer(admin_token))
        assert resp.status_code == 422


async def test_replace_moves_the_console_atomically(client: AsyncClient, admin_token: str) -> None:
    asset_id = await _asset()
    old_id = await _tag(TagStatus.ACTIVE, asset_id)
    new_id = await _tag()
    resp = await client.post(
        f"{TAGS}/{old_id}/replace",
        json={"new_tag_id": str(new_id), "reason": "Tag peeled off"},
        headers=bearer(admin_token),
    )
    assert resp.status_code == 200, resp.text
    new = resp.json()
    assert new["id"] == str(new_id) and new["status"] == "ACTIVE"
    assert new["asset"]["id"] == str(asset_id)

    old = (await client.get(f"{TAGS}/{old_id}", headers=bearer(admin_token))).json()
    assert old["status"] == "REVOKED" and old["replaced_by_id"] == str(new_id)
    assert old["revoke_reason"] == "Tag peeled off"
    assert await _actions(old_id) == ["tag.replaced"]
    assert await _actions(new_id) == ["tag.replaced"]


@pytest.mark.parametrize(
    ("old_status", "new_status"),
    [
        (TagStatus.UNASSIGNED, TagStatus.UNASSIGNED),  # nothing to move
        (TagStatus.ACTIVE, TagStatus.ACTIVE),  # target already in use
        (TagStatus.ACTIVE, TagStatus.REVOKED),  # revoked tags are never reused
    ],
)
async def test_replace_refuses_wrong_states(  # type: ignore[no-untyped-def]
    client: AsyncClient, admin_token: str, old_status, new_status
) -> None:
    old_id = await _tag(old_status, await _asset() if old_status == TagStatus.ACTIVE else None)
    new_id = await _tag(new_status, await _asset() if new_status == TagStatus.ACTIVE else None)
    resp = await client.post(
        f"{TAGS}/{old_id}/replace",
        json={"new_tag_id": str(new_id), "reason": "Swap"},
        headers=bearer(admin_token),
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "invalid_tag_state"
    async with db.get_sessionmaker()() as s:  # nothing changed
        statuses = {t.id: t.status for t in (await s.execute(select(NfcTag))).scalars()}
    assert (statuses[old_id], statuses[new_id]) == (old_status, new_status)


async def test_replace_with_itself_is_rejected(client: AsyncClient, admin_token: str) -> None:
    tag_id = await _tag(TagStatus.ACTIVE, await _asset())
    resp = await client.post(
        f"{TAGS}/{tag_id}/replace",
        json={"new_tag_id": str(tag_id), "reason": "Same"},
        headers=bearer(admin_token),
    )
    assert resp.status_code == 422


async def test_list_filters_searches_and_orders(client: AsyncClient, admin_token: str) -> None:
    asset_id = await _asset()
    active = await _tag(TagStatus.ACTIVE, asset_id)
    await _tag()
    await _tag(TagStatus.REVOKED)

    everything = (await client.get(TAGS, headers=bearer(admin_token))).json()
    assert everything["total"] == 3
    numbers = [int(t["code"][3:]) for t in everything["items"]]
    assert numbers == sorted(numbers)

    only_active = (
        await client.get(TAGS, params={"status": "ACTIVE"}, headers=bearer(admin_token))
    ).json()
    assert [t["id"] for t in only_active["items"]] == [str(active)]

    async with db.get_sessionmaker()() as s:
        serial = (await s.get(Asset, asset_id)).serial_number  # type: ignore[union-attr]
    by_serial = (
        await client.get(TAGS, params={"q": serial[-6:].lower()}, headers=bearer(admin_token))
    ).json()
    assert [t["id"] for t in by_serial["items"]] == [str(active)]
    wildcard = (await client.get(TAGS, params={"q": "%"}, headers=bearer(admin_token))).json()
    assert wildcard["total"] == 0


@pytest.mark.parametrize(
    ("role", "read", "write"),
    [(Role.VIEWER, 200, 403), (Role.SALES, 403, 403), (Role.ENGINEER, 403, 403)],
)
async def test_lifecycle_permissions(  # type: ignore[no-untyped-def]
    client: AsyncClient, make_user, role, read, write
) -> None:
    token = await login(client, await make_user(role))
    tag_id = await _tag()
    assert (await client.get(TAGS, headers=bearer(token))).status_code == read
    assert (await client.get(f"{TAGS}/{tag_id}", headers=bearer(token))).status_code == read
    for action, body in (
        ("assign", {"asset_id": str(await _asset())}),
        ("revoke", {"reason": "Nope"}),
        ("replace", {"new_tag_id": str(await _tag()), "reason": "Nope"}),
    ):
        resp = await client.post(f"{TAGS}/{tag_id}/{action}", json=body, headers=bearer(token))
        assert resp.status_code == write


async def test_resolve_follows_the_lifecycle(
    client: AsyncClient, make_user, admin_token: str
) -> None:
    """Replace a tag, then tap both: the old one says revoked, the new one opens the console."""
    asset_id = await _asset()
    old_token, new_token = new_tag_token(), new_tag_token()
    async with db.get_sessionmaker()() as s:
        old = NfcTag(code="TG-E2E1" + uuid.uuid4().hex[:4], token_hash=hash_token(old_token),
                     status=TagStatus.ACTIVE, asset_id=asset_id)  # fmt: skip
        new = NfcTag(code="TG-E2E2" + uuid.uuid4().hex[:4], token_hash=hash_token(new_token))
        s.add_all([old, new])
        await s.commit()
        old_id, new_id = old.id, new.id
    resp = await client.post(
        f"{TAGS}/{old_id}/replace",
        json={"new_tag_id": str(new_id), "reason": "Replaced"},
        headers=bearer(admin_token),
    )
    assert resp.status_code == 200
    engineer = await login(client, await make_user(Role.ENGINEER))
    old_tap = await client.post(RESOLVE, json={"token": old_token}, headers=bearer(engineer))
    new_tap = await client.post(RESOLVE, json={"token": new_token}, headers=bearer(engineer))
    assert old_tap.json()["outcome"] == "tag_revoked"
    assert new_tap.json()["outcome"] == "ready_to_verify"
    assert new_tap.json()["asset"]["id"] == str(asset_id)
