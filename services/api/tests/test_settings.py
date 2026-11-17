"""Settings screen API (E12-11): values in force, validated changes, audit, effect on the rules."""

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core import db
from app.core.rules import image_quality_rules, verification_rules
from app.models import AppSetting, AuditLog
from app.models.enums import Role
from app.modules.notifications.service import notification_rules
from tests.conftest import bearer, login

URL = "/api/v1/settings"


@pytest.fixture
async def admin(client: AsyncClient, make_user) -> str:  # type: ignore[no-untyped-def]
    return await login(client, await make_user(Role.ADMIN))


@pytest.fixture
async def restore_settings():  # type: ignore[no-untyped-def]
    """app_settings is seeded reference data that survives test cleanup: put it back."""
    async with db.get_sessionmaker()() as s:
        saved = {r.key: dict(r.value) for r in (await s.execute(select(AppSetting))).scalars()}
    yield
    async with db.get_sessionmaker()() as s:
        for row in (await s.execute(select(AppSetting))).scalars():
            if row.key in saved:
                row.value = saved[row.key]
            else:
                await s.delete(row)
        await s.commit()


async def test_shows_the_rules_in_force(client: AsyncClient, admin: str) -> None:
    out = (await client.get(URL, headers=bearer(admin))).json()
    assert out["geofence"] == {"default_radius_m": 100}
    assert out["location"] == {"weak_accuracy_m": 50.0}  # not stored: built-in default
    assert out["photos"] == {"min_blur_score": 60.0, "min_brightness": 40.0,
                             "max_brightness": 235.0, "max_photo_age_min": 30.0}  # fmt: skip
    assert out["anomalies"] == {"window_days": 7, "max_manual_entries": 2, "max_exceptions": 3}
    assert out["verification"] == {"overdue_after_days": 60}
    assert out["console_models"] == {"allowed_ref_numbers": ["825D", "825Dx"]}
    assert out["notifications"] == {"email_enabled": True, "sms_enabled": True,
                                    "email_min_severity": "REVIEW",
                                    "sms_min_severity": "EXCEPTION"}  # fmt: skip
    assert out["retention"] == {"notifications_days": 90, "sessions_days": 30}
    assert out["changes"] == []


@pytest.mark.usefixtures("restore_settings")
async def test_changes_apply_at_once_keep_hidden_fields_and_are_audited(
    client: AsyncClient, admin: str
) -> None:
    body = {
        "geofence": {"default_radius_m": 150},
        "location": {"weak_accuracy_m": 30},
        "photos": {"min_blur_score": 80, "min_brightness": 40, "max_brightness": 235,
                   "max_photo_age_min": 45},
        "console_models": {"allowed_ref_numbers": [" 825D ", "825d", "900X"]},
        "notifications": {"email_enabled": True, "sms_enabled": False,
                          "email_min_severity": "EXCEPTION", "sms_min_severity": "EXCEPTION"},
    }  # fmt: skip
    resp = await client.put(URL, json=body, headers=bearer(admin))
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert out["geofence"]["default_radius_m"] == 150
    assert out["console_models"]["allowed_ref_numbers"] == ["825D", "900X"]  # tidied, no repeats
    assert {c["section"] for c in out["changes"]} == {
        "geofence", "location", "photos", "console_models", "notifications",
    }  # fmt: skip
    assert out["changes"][0]["updated_by"]["full_name"] == "Test Admin"

    async with db.get_sessionmaker()() as s:
        rules = await verification_rules(s)
        assert rules.default_radius_m == 150 and rules.weak_accuracy_m == 30
        assert rules.max_photo_age_min == 45
        quality = await image_quality_rules(s)
        assert quality.min_blur_score == 80
        assert quality.duplicate_phash_distance == 6  # not on the screen: kept
        assert quality.max_capture_age_s == 300
        notify = await notification_rules(s)
        assert notify.sms_enabled is False and notify.email_min_severity == "EXCEPTION"
        audits = {
            a.entity_id: a
            for a in (
                await s.execute(select(AuditLog).where(AuditLog.action == "settings.updated"))
            ).scalars()
        }
    assert set(audits) == {"geofence", "location", "image_quality", "asset_models",
                           "notifications"}  # fmt: skip
    assert audits["geofence"].before == {"default_radius_m": 100}
    assert audits["geofence"].after == {"default_radius_m": 150}
    assert audits["image_quality"].after == {"min_blur_score": 80.0, "max_photo_age_min": 45.0}

    again = await client.put(URL, json={"geofence": {"default_radius_m": 150}},
                             headers=bearer(admin))  # fmt: skip
    assert again.status_code == 200
    async with db.get_sessionmaker()() as s:  # nothing changed: no new audit entry
        count = len(
            (await s.execute(select(AuditLog).where(AuditLog.action == "settings.updated"))).all()
        )
    assert count == 5


@pytest.mark.parametrize(
    "body",
    [
        {"geofence": {"default_radius_m": 5}},
        {"geofence": {"default_radius_m": 99_999}},
        {"anomalies": {"window_days": 0, "max_manual_entries": 2, "max_exceptions": 3}},
        {"verification": {"overdue_after_days": 1000}},
        {"photos": {"min_blur_score": 60, "min_brightness": 200, "max_brightness": 100,
                    "max_photo_age_min": 30}},
        {"console_models": {"allowed_ref_numbers": ["=cmd|' /C calc'!A0"]}},
        {"notifications": {"email_enabled": True, "sms_enabled": True,
                           "email_min_severity": "LOUD", "sms_min_severity": "EXCEPTION"}},
        {"geofence": {"default_radius_m": 100, "extra": 1}},
        {"unknown_section": {}},
    ],
)  # fmt: skip
async def test_impossible_values_are_refused(client: AsyncClient, admin: str, body: dict) -> None:  # type: ignore[type-arg]
    resp = await client.put(URL, json=body, headers=bearer(admin))
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"
    async with db.get_sessionmaker()() as s:
        assert (await verification_rules(s)).default_radius_m == 100


@pytest.mark.parametrize("role", [Role.VIEWER, Role.ENGINEER, Role.SALES])
async def test_settings_are_for_admins_only(client: AsyncClient, make_user, role: Role) -> None:  # type: ignore[no-untyped-def]
    token = await login(client, await make_user(role))
    assert (await client.get(URL, headers=bearer(token))).status_code == 403
    put = await client.put(URL, json={"geofence": {"default_radius_m": 200}},
                           headers=bearer(token))  # fmt: skip
    assert put.status_code == 403
