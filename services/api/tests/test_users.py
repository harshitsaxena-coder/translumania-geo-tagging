import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core import db
from app.models import AuditLog
from app.models.enums import Role
from tests.conftest import PASSWORD, bearer, login

USERS = "/api/v1/users"
NEW_USER = {
    "email": "Engineer.One@Example.com",
    "full_name": "Engineer One",
    "mobile": "+91 98765-43210",
    "role": "ENGINEER",
    "region": "North",
    "password": "Field-work-2026",
}


@pytest.fixture
async def admin_token(client: AsyncClient, make_user) -> str:  # type: ignore[no-untyped-def]
    return await login(client, await make_user(Role.ADMIN))


async def test_admin_creates_user_with_normalised_fields(
    client: AsyncClient, admin_token: str
) -> None:
    resp = await client.post(USERS, json=NEW_USER, headers=bearer(admin_token))
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["email"] == "engineer.one@example.com"
    assert body["mobile"] == "+919876543210"
    assert "password" not in body and "password_hash" not in body

    async with db.get_sessionmaker()() as s:
        entry = (
            await s.execute(select(AuditLog).where(AuditLog.action == "user.created"))
        ).scalar_one()
        assert entry.after is not None and entry.after["role"] == "ENGINEER"
        assert "password" not in str(entry.after)


async def test_new_user_can_log_in(client: AsyncClient, admin_token: str) -> None:
    await client.post(USERS, json=NEW_USER, headers=bearer(admin_token))
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "engineer.one@example.com", "password": NEW_USER["password"]},
    )
    assert resp.status_code == 200


async def test_duplicate_email_is_case_insensitive(client: AsyncClient, admin_token: str) -> None:
    assert (await client.post(USERS, json=NEW_USER, headers=bearer(admin_token))).status_code == 201
    dup = {**NEW_USER, "email": "ENGINEER.ONE@example.com"}
    resp = await client.post(USERS, json=dup, headers=bearer(admin_token))
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "email_taken"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("password", "short1"),
        ("password", "Christopher"),  # common (SecLists top 10k), case ignored
        ("password", "1q2w3e4r5t"),  # common
        ("password", "i love translumania"),  # about the company
        ("password", "MyPassword-77"),
        ("password", "aaaaaaaaaa1"),  # too simple
        ("password", "engineer.one-2026x"),
        ("mobile", "12ab"),
        ("role", "SUPERUSER"),
        ("email", "not-an-email"),
    ],
)
async def test_create_user_validation(
    client: AsyncClient, admin_token: str, field: str, value: str
) -> None:
    resp = await client.post(USERS, json={**NEW_USER, field: value}, headers=bearer(admin_token))
    assert resp.status_code == 422


async def test_any_characters_are_allowed_in_a_password(
    client: AsyncClient, admin_token: str
) -> None:
    """ASVS 5.0 6.2.5: no composition rules; a long passphrase of letters only is fine."""
    body = {**NEW_USER, "email": "phrase.user@example.com", "password": "quiet harbour lantern"}
    resp = await client.post(USERS, json=body, headers=bearer(admin_token))
    assert resp.status_code == 201, resp.text


async def test_unknown_fields_are_rejected(client: AsyncClient, admin_token: str) -> None:
    resp = await client.post(
        USERS, json={**NEW_USER, "is_superuser": True}, headers=bearer(admin_token)
    )
    assert resp.status_code == 422


@pytest.mark.parametrize("role", [Role.SALES, Role.ENGINEER, Role.VIEWER])
async def test_non_admins_cannot_manage_users(client: AsyncClient, make_user, role: Role) -> None:
    token = await login(client, await make_user(role))
    assert (await client.get(USERS, headers=bearer(token))).status_code == 403
    assert (await client.post(USERS, json=NEW_USER, headers=bearer(token))).status_code == 403


async def test_list_search_filter_and_paginate(
    client: AsyncClient, make_user, admin_token: str
) -> None:
    for _ in range(3):
        await make_user(Role.ENGINEER)
    await make_user(Role.SALES)
    resp = await client.get(
        USERS, params={"role": "ENGINEER", "limit": 2}, headers=bearer(admin_token)
    )
    body = resp.json()
    assert resp.status_code == 200
    assert body["total"] == 3 and len(body["items"]) == 2 and body["limit"] == 2

    resp = await client.get(USERS, params={"q": "sales"}, headers=bearer(admin_token))
    assert resp.json()["total"] == 1


async def test_search_treats_wildcards_literally(
    client: AsyncClient, make_user, admin_token: str
) -> None:
    await make_user(Role.ENGINEER)
    resp = await client.get(USERS, params={"q": "%"}, headers=bearer(admin_token))
    assert resp.json()["total"] == 0


async def test_page_size_is_capped(client: AsyncClient, admin_token: str) -> None:
    resp = await client.get(USERS, params={"limit": 1000}, headers=bearer(admin_token))
    assert resp.status_code == 422


async def test_deactivation_takes_effect_immediately(
    client: AsyncClient, make_user, admin_token: str
) -> None:
    eng = await make_user(Role.ENGINEER)
    eng_token = await login(client, eng)
    resp = await client.patch(
        f"{USERS}/{eng.user.id}", json={"is_active": False}, headers=bearer(admin_token)
    )
    assert resp.status_code == 200 and resp.json()["is_active"] is False
    # The engineer's still-unexpired access token no longer works.
    assert (await client.get("/api/v1/auth/me", headers=bearer(eng_token))).status_code == 401


async def test_role_change_is_audited_with_diff(
    client: AsyncClient, make_user, admin_token: str
) -> None:
    eng = await make_user(Role.ENGINEER)
    await client.patch(
        f"{USERS}/{eng.user.id}",
        json={"role": "VIEWER", "full_name": "Test Engineer"},
        headers=bearer(admin_token),
    )
    async with db.get_sessionmaker()() as s:
        entry = (
            await s.execute(select(AuditLog).where(AuditLog.action == "user.updated"))
        ).scalar_one()
    assert entry.before == {"role": "ENGINEER"}
    assert entry.after == {"role": "VIEWER"}


async def test_admin_cannot_deactivate_or_demote_self(client: AsyncClient, make_user) -> None:
    admin = await make_user(Role.ADMIN)
    token = await login(client, admin)
    for change in ({"is_active": False}, {"role": "VIEWER"}):
        resp = await client.patch(f"{USERS}/{admin.user.id}", json=change, headers=bearer(token))
        assert resp.status_code == 400
        assert resp.json()["error"]["code"] == "self_modification"


async def test_reset_password_unlocks_and_revokes(
    client: AsyncClient, make_user, admin_token: str
) -> None:
    eng = await make_user(Role.ENGINEER)
    for _ in range(5):
        await client.post(
            "/api/v1/auth/login", json={"email": eng.email, "password": "Bad-pass-000"}
        )
    resp = await client.post(
        f"{USERS}/{eng.user.id}/reset-password",
        json={"new_password": "Reset-pass-2026"},
        headers=bearer(admin_token),
    )
    assert resp.status_code == 204
    ok = await client.post(
        "/api/v1/auth/login", json={"email": eng.email, "password": "Reset-pass-2026"}
    )
    assert ok.status_code == 200
    old = await client.post("/api/v1/auth/login", json={"email": eng.email, "password": PASSWORD})
    assert old.status_code == 401


async def test_get_missing_user_returns_404(client: AsyncClient, admin_token: str) -> None:
    resp = await client.get(
        f"{USERS}/00000000-0000-0000-0000-000000000000", headers=bearer(admin_token)
    )
    assert resp.status_code == 404
    bad = await client.get(f"{USERS}/not-a-uuid", headers=bearer(admin_token))
    assert bad.status_code == 422


@pytest.mark.parametrize("field", ["role", "full_name", "is_active"])
async def test_patch_rejects_null_for_required_fields(
    client: AsyncClient, make_user, admin_token: str, field: str
) -> None:
    eng = await make_user(Role.ENGINEER)
    resp = await client.patch(
        f"{USERS}/{eng.user.id}", json={field: None}, headers=bearer(admin_token)
    )
    assert resp.status_code == 422, resp.text
    error = resp.json()["error"]
    assert error["code"] == "validation_error"
    assert [d["field"] for d in error["details"]] == [field]


async def test_patch_can_clear_optional_fields(client: AsyncClient, admin_token: str) -> None:
    created = (await client.post(USERS, json=NEW_USER, headers=bearer(admin_token))).json()
    resp = await client.patch(
        f"{USERS}/{created['id']}",
        json={"mobile": None, "region": None},
        headers=bearer(admin_token),
    )
    assert resp.status_code == 200
    assert resp.json()["mobile"] is None and resp.json()["region"] is None


async def test_reset_password_applies_email_name_rule(
    client: AsyncClient, make_user, admin_token: str
) -> None:
    eng = await make_user(Role.ENGINEER)
    local = eng.email.split("@")[0]
    resp = await client.post(
        f"{USERS}/{eng.user.id}/reset-password",
        json={"new_password": f"{local.upper()}-2026"},
        headers=bearer(admin_token),
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["details"][0]["field"] == "new_password"
