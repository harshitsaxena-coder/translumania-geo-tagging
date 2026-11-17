import asyncio
from datetime import UTC, datetime, timedelta

import jwt
from httpx import AsyncClient
from sqlalchemy import func, select

from app.core import db
from app.core.config import get_settings
from app.models import AuditLog, RefreshToken, User
from app.models.enums import Role
from tests.conftest import PASSWORD, bearer, login

LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"


async def _audit_actions(user_id) -> list[str]:  # type: ignore[no-untyped-def]
    async with db.get_sessionmaker()() as s:
        rows = await s.execute(
            select(AuditLog.action).where(AuditLog.entity_id == str(user_id)).order_by(AuditLog.id)
        )
        return list(rows.scalars())


async def test_login_success_sets_hardened_refresh_cookie(client: AsyncClient, make_user) -> None:
    acc = await make_user(Role.ENGINEER)
    resp = await client.post(LOGIN, json={"email": acc.email.upper(), "password": PASSWORD})
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == acc.email
    assert "password_hash" not in body["user"]

    cookie = resp.headers["set-cookie"].lower()
    for attr in ("httponly", "secure", "samesite=strict", "path=/api/v1/auth"):
        assert attr in cookie
    assert await _audit_actions(acc.user.id) == ["auth.login"]


async def test_wrong_password_and_unknown_email_look_identical(
    client: AsyncClient, make_user
) -> None:
    acc = await make_user()
    wrong = await client.post(LOGIN, json={"email": acc.email, "password": "Wrong-pass-99"})
    unknown = await client.post(
        LOGIN, json={"email": "nobody@example.com", "password": "Wrong-pass-99"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert wrong.json()["error"]["code"] == unknown.json()["error"]["code"] == "invalid_credentials"


async def test_account_locks_after_repeated_failures(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    for _ in range(get_settings().max_failed_logins):
        assert (
            await client.post(LOGIN, json={"email": acc.email, "password": "Nope-12345"})
        ).status_code == 401
    # Even the right password is refused while locked.
    locked = await client.post(LOGIN, json={"email": acc.email, "password": PASSWORD})
    assert locked.status_code == 401
    assert "auth.login_failed" in await _audit_actions(acc.user.id)
    async with db.get_sessionmaker()() as s:
        user = await s.get(User, acc.user.id)
        assert user is not None and user.locked_until is not None

    # A locked account answers exactly like an unknown email (no account enumeration), and the
    # message tells real users about the lockout.
    unknown = await client.post(LOGIN, json={"email": "nobody@example.com", "password": PASSWORD})
    assert locked.json()["error"]["code"] == unknown.json()["error"]["code"]
    assert locked.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert "locked for 15 minutes" in locked.json()["error"]["message"]


async def test_concurrent_failures_are_all_counted(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    attempts = [
        client.post(LOGIN, json={"email": acc.email, "password": "Nope-12345"}) for _ in range(4)
    ]
    await asyncio.gather(*attempts)
    async with db.get_sessionmaker()() as s:
        user = await s.get(User, acc.user.id)
        assert user is not None and user.failed_login_count == 4


async def test_successful_login_resets_failure_counter(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    await client.post(LOGIN, json={"email": acc.email, "password": "Nope-12345"})
    await login(client, acc)
    async with db.get_sessionmaker()() as s:
        user = await s.get(User, acc.user.id)
        assert user is not None and user.failed_login_count == 0 and user.last_login_at is not None


async def test_inactive_user_cannot_login(client: AsyncClient, make_user) -> None:
    acc = await make_user(active=False)
    resp = await client.post(LOGIN, json={"email": acc.email, "password": PASSWORD})
    assert resp.status_code == 401


async def test_me_requires_valid_token(client: AsyncClient, make_user) -> None:
    acc = await make_user(Role.SALES)
    assert (await client.get(ME)).status_code == 401
    assert (await client.get(ME, headers=bearer("garbage"))).status_code == 401
    token = await login(client, acc)
    resp = await client.get(ME, headers=bearer(token))
    assert resp.status_code == 200
    assert resp.json()["role"] == "SALES"


async def test_forged_tokens_are_rejected(client: AsyncClient, make_user) -> None:
    acc = await make_user(Role.ENGINEER)
    now = datetime.now(UTC)
    claims = {
        "sub": str(acc.user.id),
        "role": "ADMIN",
        "pwv": 0,
        "typ": "access",
        "iss": "geo-tagging",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    wrong_key = jwt.encode(claims, "x" * 40, algorithm="HS256")
    alg_none = jwt.encode(claims, None, algorithm="none")
    expired = jwt.encode(
        {**claims, "exp": now - timedelta(seconds=1)},
        get_settings().jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    for token in (wrong_key, alg_none, expired):
        assert (await client.get(ME, headers=bearer(token))).status_code == 401


async def test_refresh_rotates_token(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    await login(client, acc)
    first = client.cookies.get("geo_refresh")
    resp = await client.post(REFRESH)
    assert resp.status_code == 200
    second = client.cookies.get("geo_refresh")
    assert first and second and first != second
    assert (await client.get(ME, headers=bearer(resp.json()["access_token"]))).status_code == 200


def _use_cookie(client: AsyncClient, token: str | None) -> None:
    assert token
    client.cookies.set("geo_refresh", token, domain="api.test", path="/api/v1/auth")


async def test_reused_refresh_token_revokes_whole_family(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    await login(client, acc)
    stolen = client.cookies.get("geo_refresh")
    assert (await client.post(REFRESH)).status_code == 200
    # The legitimate client keeps using its new token, so the old one is no longer a "retry".
    assert (await client.post(REFRESH)).status_code == 200
    legit = client.cookies.get("geo_refresh")

    _use_cookie(client, stolen)
    assert (await client.post(REFRESH)).status_code == 401

    # The legitimate (newer) token is now dead too.
    _use_cookie(client, legit)
    assert (await client.post(REFRESH)).status_code == 401
    assert "auth.refresh_reuse" in await _audit_actions(acc.user.id)


async def test_lost_refresh_response_is_retried_within_grace(
    client: AsyncClient, make_user
) -> None:
    """Phone on a weak network: the server rotated A->B but the response never arrived, so the
    client presents A again. It must stay signed in, not be treated as a thief."""
    acc = await make_user()
    await login(client, acc)
    token_a = client.cookies.get("geo_refresh")
    assert (await client.post(REFRESH)).status_code == 200  # response "lost": B never used
    token_b = client.cookies.get("geo_refresh")

    _use_cookie(client, token_a)
    retry = await client.post(REFRESH)
    assert retry.status_code == 200
    token_c = client.cookies.get("geo_refresh")
    assert token_c not in (token_a, token_b)
    assert (await client.get(ME, headers=bearer(retry.json()["access_token"]))).status_code == 200

    # The session carries on normally from the retried token.
    assert (await client.post(REFRESH)).status_code == 200
    actions = await _audit_actions(acc.user.id)
    assert "auth.refresh_retry" in actions and "auth.refresh_reuse" not in actions

    # Only one live token remains in the family.
    async with db.get_sessionmaker()() as s:
        live = (
            await s.execute(
                select(func.count())
                .select_from(RefreshToken)
                .where(RefreshToken.user_id == acc.user.id, RefreshToken.revoked_at.is_(None))
            )
        ).scalar_one()
    assert live == 1


async def test_concurrent_refreshes_with_one_cookie_both_succeed(
    client: AsyncClient, make_user
) -> None:
    """Two tabs (or an NFC tap opening a new tab) refreshing at the same moment."""
    acc = await make_user()
    await login(client, acc)
    first, second = await asyncio.gather(client.post(REFRESH), client.post(REFRESH))
    assert first.status_code == second.status_code == 200
    assert "auth.refresh_reuse" not in await _audit_actions(acc.user.id)


async def test_reuse_after_grace_window_revokes_family(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    await login(client, acc)
    token_a = client.cookies.get("geo_refresh")
    assert (await client.post(REFRESH)).status_code == 200
    token_b = client.cookies.get("geo_refresh")
    async with db.get_sessionmaker()() as s:
        old = (
            await s.execute(select(RefreshToken).where(RefreshToken.replaced_by_id.is_not(None)))
        ).scalar_one()
        grace = get_settings().refresh_reuse_grace_seconds
        old.revoked_at = datetime.now(UTC) - timedelta(seconds=grace + 5)
        await s.commit()

    _use_cookie(client, token_a)
    assert (await client.post(REFRESH)).status_code == 401
    _use_cookie(client, token_b)
    assert (await client.post(REFRESH)).status_code == 401
    assert "auth.refresh_reuse" in await _audit_actions(acc.user.id)


async def test_grace_window_can_be_disabled(app, client: AsyncClient, make_user) -> None:  # type: ignore[no-untyped-def]
    strict = get_settings().model_copy(update={"refresh_reuse_grace_seconds": 0})
    app.dependency_overrides[get_settings] = lambda: strict
    try:
        acc = await make_user()
        await login(client, acc)
        token_a = client.cookies.get("geo_refresh")
        assert (await client.post(REFRESH)).status_code == 200
        _use_cookie(client, token_a)
        assert (await client.post(REFRESH)).status_code == 401
    finally:
        app.dependency_overrides.clear()


async def test_logged_out_token_is_not_retried(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    await login(client, acc)
    token_a = client.cookies.get("geo_refresh")
    assert (await client.post(REFRESH)).status_code == 200
    assert (await client.post(LOGOUT)).status_code == 204
    _use_cookie(client, token_a)  # rotated a moment ago, but the whole family was logged out
    assert (await client.post(REFRESH)).status_code == 401


async def test_remember_me_off_gives_session_cookie_and_short_ttl(
    client: AsyncClient, make_user
) -> None:
    acc = await make_user()
    resp = await client.post(
        LOGIN, json={"email": acc.email, "password": PASSWORD, "remember": False}
    )
    assert resp.status_code == 200
    assert "max-age" not in resp.headers["set-cookie"].lower()

    refreshed = await client.post(REFRESH)
    assert refreshed.status_code == 200
    assert "max-age" not in refreshed.headers["set-cookie"].lower()  # choice survives rotation

    async with db.get_sessionmaker()() as s:
        rows = (
            await s.execute(select(RefreshToken).where(RefreshToken.user_id == acc.user.id))
        ).scalars()
        for row in rows:
            assert row.persistent is False
            ttl = (row.expires_at - row.created_at).total_seconds()
            assert ttl <= get_settings().session_refresh_ttl_seconds + 5


async def test_remember_me_defaults_to_persistent_cookie(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    resp = await client.post(LOGIN, json={"email": acc.email, "password": PASSWORD})
    assert f"max-age={get_settings().refresh_token_ttl_seconds}" in (
        resp.headers["set-cookie"].lower()
    )


async def test_refresh_without_cookie_fails(client: AsyncClient) -> None:
    resp = await client.post(REFRESH)
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "invalid_token"


async def test_expired_refresh_token_fails(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    await login(client, acc)
    async with db.get_sessionmaker()() as s:
        token = (
            await s.execute(select(RefreshToken).where(RefreshToken.user_id == acc.user.id))
        ).scalar_one()
        token.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        await s.commit()
    assert (await client.post(REFRESH)).status_code == 401


async def test_logout_revokes_refresh_token(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    await login(client, acc)
    token = client.cookies.get("geo_refresh")
    resp = await client.post(LOGOUT)
    assert resp.status_code == 204
    client.cookies.set("geo_refresh", token, domain="api.test", path="/api/v1/auth")
    assert (await client.post(REFRESH)).status_code == 401


async def test_cookie_endpoints_reject_foreign_origin(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    await login(client, acc)
    resp = await client.post(REFRESH, headers={"Origin": "https://evil.test"})
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "bad_origin"


async def test_change_password_invalidates_old_sessions(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    old_access = await login(client, acc)
    old_refresh = client.cookies.get("geo_refresh")
    await asyncio.sleep(1.05)  # password version has one-second resolution

    resp = await client.post(
        "/api/v1/auth/change-password",
        headers=bearer(old_access),
        json={"current_password": PASSWORD, "new_password": "Brand-new-pass-7"},
    )
    assert resp.status_code == 200
    new_access = resp.json()["access_token"]

    assert (await client.get(ME, headers=bearer(old_access))).status_code == 401
    assert (await client.get(ME, headers=bearer(new_access))).status_code == 200
    client.cookies.set("geo_refresh", old_refresh, domain="api.test", path="/api/v1/auth")
    assert (await client.post(REFRESH)).status_code == 401
    assert (
        await client.post(LOGIN, json={"email": acc.email, "password": "Brand-new-pass-7"})
    ).status_code == 200


async def test_change_password_requires_current_password(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    token = await login(client, acc)
    resp = await client.post(
        "/api/v1/auth/change-password",
        headers=bearer(token),
        json={"current_password": "Wrong-pass-1", "new_password": "Brand-new-pass-7"},
    )
    assert resp.status_code == 401


async def test_login_validation_errors_are_structured(client: AsyncClient) -> None:
    resp = await client.post(LOGIN, json={"email": "not-an-email", "password": "x" * 500})
    assert resp.status_code == 422
    fields = {d["field"] for d in resp.json()["error"]["details"]}
    assert fields == {"email", "password"}


async def test_refresh_tokens_are_stored_hashed(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    await login(client, acc)
    plain = client.cookies.get("geo_refresh")
    async with db.get_sessionmaker()() as s:
        stored = (
            await s.execute(
                select(func.count())
                .select_from(RefreshToken)
                .where(RefreshToken.token_hash == plain)
            )
        ).scalar_one()
    assert stored == 0


async def test_change_password_applies_email_name_rule(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    token = await login(client, acc)
    resp = await client.post(
        "/api/v1/auth/change-password",
        headers=bearer(token),
        json={"current_password": PASSWORD, "new_password": f"{acc.email.split('@')[0]}-77"},
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["details"][0]["field"] == "new_password"


async def test_change_password_keeps_remember_me_choice(client: AsyncClient, make_user) -> None:
    acc = await make_user()
    resp = await client.post(
        LOGIN, json={"email": acc.email, "password": PASSWORD, "remember": False}
    )
    await asyncio.sleep(1.05)  # password version has one-second resolution
    changed = await client.post(
        "/api/v1/auth/change-password",
        headers=bearer(resp.json()["access_token"]),
        json={"current_password": PASSWORD, "new_password": "Brand-new-pass-7"},
    )
    assert changed.status_code == 200
    assert "max-age" not in changed.headers["set-cookie"].lower()
