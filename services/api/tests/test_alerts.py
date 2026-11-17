"""Alerts (E11-7, E11-8, E11-10): generation from visits, rollups, overdue, lifecycle actions."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.core import db
from app.core.config import get_settings
from app.core.deps import _vision
from app.core.rules import VerificationRules
from app.core.vision import VisionClient
from app.models import Alert, Asset, AuditLog, Visit
from app.models.enums import AlertStatus, AlertType, AssetStatus, Role, VisitStatus, VisitType
from app.modules.alerts.generation import flag_overdue, raise_for_registration
from tests.conftest import bearer, login
from tests.test_visits import Vision, _body, _console, _fallback, _photo, _visit

pytestmark = pytest.mark.usefixtures("storage_ready")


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


@pytest.fixture
async def admin(client: AsyncClient, make_user) -> str:  # type: ignore[no-untyped-def]
    return await login(client, await make_user(Role.ADMIN))


async def _alerts(**where: Any) -> list[Alert]:
    async with db.get_sessionmaker()() as s:
        stmt = select(Alert).order_by(Alert.created_at)
        for column, value in where.items():
            stmt = stmt.where(getattr(Alert, column) == value)
        return list((await s.execute(stmt)).scalars().all())


async def _actions() -> list[str]:
    async with db.get_sessionmaker()() as s:
        return list((await s.execute(select(AuditLog.action))).scalars().all())


async def _far_visit(client: AsyncClient, engineer: str, tag: str) -> dict[str, Any]:
    resp = await _visit(client, engineer, _body(tag, await _photo(client, engineer), 2000))
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------- generation


async def test_exception_visit_raises_one_alert_and_repeats_are_grouped(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    tag, asset_id = await _console()
    first = await _far_visit(client, engineer, tag)
    [alert] = await _alerts(asset_id=asset_id)
    assert alert.type == AlertType.LOCATION_MISMATCH and alert.severity.value == "EXCEPTION"
    assert alert.status == AlertStatus.OPEN and alert.visit_id == uuid.UUID(first["visit_id"])
    assert "2.0 km" in alert.message
    assert "alert.created" in await _actions()

    second = await _far_visit(client, engineer, tag)
    [same] = await _alerts(asset_id=asset_id)  # grouped, not a new alert
    assert same.id == alert.id and same.details["count"] == 2
    assert same.visit_id == uuid.UUID(second["visit_id"])
    assert len(same.details["occurrences"]) == 2


async def test_review_alert_escalates_to_exception(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    tag, asset_id = await _console()
    vision.blur = 20.0  # blurry → IMAGE_ISSUE review
    await _visit(client, engineer, _body(tag, await _photo(client, engineer)))
    [alert] = await _alerts(asset_id=asset_id, type=AlertType.IMAGE_ISSUE)
    assert alert.severity.value == "REVIEW"
    vision.blur = 250.0
    data = b"\xff\xd8\xff\xe0" + b"reused" * 50 + b"\xff\xd9"
    await _photo(client, engineer, data)
    await _visit(client, engineer, _body(tag, await _photo(client, engineer, data)))  # reused
    [alert] = await _alerts(asset_id=asset_id, type=AlertType.IMAGE_ISSUE)
    assert alert.severity.value == "EXCEPTION"
    assert "alert.escalated" in await _actions()


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"floor": "3"}, AlertType.DATA_MISMATCH),
        ({"condition": "DAMAGED"}, AlertType.CONDITION_REPORTED),
    ],
)
async def test_review_problems_map_to_alert_types(
    client: AsyncClient, engineer: str, vision: Vision, changes: dict[str, str], expected: AlertType
) -> None:
    tag, asset_id = await _console()
    await _visit(client, engineer, _body(tag, await _photo(client, engineer), **changes))
    [alert] = await _alerts(asset_id=asset_id)
    assert alert.type == expected and alert.severity.value == "REVIEW"


async def test_label_scans_raise_tag_or_data_alerts(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    _, asset_id = await _console()
    async with db.get_sessionmaker()() as s:
        asset = await s.get(Asset, asset_id)
        assert asset is not None
        vision.label_serial = asset.serial_number
    label = await _photo(client, engineer, kind="LABEL_PHOTO")
    body = _fallback(asset_id, await _photo(client, engineer), "LABEL_SCAN", label_image_id=label)
    await _visit(client, engineer, body)
    assert [a.type for a in await _alerts(asset_id=asset_id)] == [AlertType.TAG_REPLACEMENT]

    _, other_id = await _console()
    vision.label_serial = "SOMEONEELSE"
    label = await _photo(client, engineer, kind="LABEL_PHOTO")
    body = _fallback(other_id, await _photo(client, engineer), "LABEL_SCAN", label_image_id=label)
    await _visit(client, engineer, body)
    [mismatch] = await _alerts(asset_id=other_id)
    assert mismatch.type == AlertType.DATA_MISMATCH and mismatch.severity.value == "EXCEPTION"


async def test_repeated_exceptions_roll_up_per_console_and_per_engineer(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    tag, asset_id = await _console()
    for _ in range(3):
        await _far_visit(client, engineer, tag)
    rollups = await _alerts(type=AlertType.MULTIPLE_ANOMALIES)
    by_key = {a.dedupe_key: a for a in rollups}
    console = by_key[f"MULTIPLE_ANOMALIES:{asset_id}"]
    assert console.message == "3 exceptions on this console in the last 7 days."
    engineer_alert = next(a for a in rollups if a.subject_user_id is not None)
    assert engineer_alert.asset_id is None and "3 exceptions in visits by" in engineer_alert.message


async def test_registration_flags_become_review_alerts(client: AsyncClient, make_user) -> None:
    account = await make_user(Role.SALES)
    _, asset_id = await _console()
    async with db.get_sessionmaker()() as s:
        asset = await s.get(Asset, asset_id)
        assert asset is not None
        visit = Visit(id=uuid.uuid4(), asset_id=asset_id, user_id=account.user.id,
                      type=VisitType.REGISTRATION, entry_method="NFC", status=VisitStatus.PENDING,
                      validation={})  # fmt: skip
        s.add(visit)
        await s.flush()
        alerts = await raise_for_registration(
            s, get_settings(), visit=visit, asset=asset,
            flags=["gps_weak", "serial_corrected", "ref_not_allowed", "photo_blurry", "unknown"],
            user=account.user, now=datetime.now(UTC), ip=None,
        )  # fmt: skip
        await s.commit()
    by_type = {a.type: a for a in alerts}
    assert set(by_type) == {
        AlertType.LOCATION_MISMATCH, AlertType.DATA_MISMATCH, AlertType.IMAGE_ISSUE,
    }  # fmt: skip
    data = by_type[AlertType.DATA_MISMATCH]
    assert data.message.startswith("Registration: ") and "changed by hand" in data.message
    assert all(a.severity.value == "REVIEW" for a in alerts)


async def test_overdue_consoles_are_flagged_once_and_cleared_by_a_visit(
    client: AsyncClient, engineer: str, vision: Vision
) -> None:
    tag, asset_id = await _console()
    _, recent_id = await _console()
    async with db.get_sessionmaker()() as s:
        old = await s.get(Asset, asset_id)
        assert old is not None
        old.last_visit_at = datetime.now(UTC) - timedelta(days=61)
        await s.commit()
        assert await flag_overdue(s, get_settings(), VerificationRules()) == 1
        assert await flag_overdue(s, get_settings(), VerificationRules()) == 0  # no duplicates
    [overdue] = await _alerts(type=AlertType.OVERDUE_VISIT)
    assert overdue.asset_id == asset_id and "No visit since" in overdue.message
    assert not await _alerts(asset_id=recent_id)

    await _visit(client, engineer, _body(tag, await _photo(client, engineer)))
    [closed] = await _alerts(type=AlertType.OVERDUE_VISIT)
    assert closed.status == AlertStatus.RESOLVED and closed.resolution_note.startswith("Visited on")


# ---------------------------------------------------------------- lifecycle API


async def test_list_filters_summary_and_order(
    client: AsyncClient, engineer: str, admin: str, vision: Vision
) -> None:
    review_tag, _ = await _console()
    far_tag, far_id = await _console()
    await _visit(client, engineer, _body(review_tag, await _photo(client, engineer), floor="5"))
    await _far_visit(client, engineer, far_tag)

    page = (await client.get("/api/v1/alerts", headers=bearer(admin))).json()
    assert page["total"] == 2
    assert [a["severity"] for a in page["items"]] == ["EXCEPTION", "REVIEW"]  # exceptions first
    first = page["items"][0]
    assert first["asset"]["id"] == str(far_id) and first["asset"]["hospital"]["city"] == "Pune"
    assert first["occurrences"] == 1

    by_type = (await client.get("/api/v1/alerts?type=DATA_MISMATCH", headers=bearer(admin))).json()
    assert [a["type"] for a in by_type["items"]] == ["DATA_MISMATCH"]
    by_q = (await client.get("/api/v1/alerts?q=2.0%20km", headers=bearer(admin))).json()
    assert by_q["total"] == 1
    paged = (await client.get("/api/v1/alerts?limit=1&offset=1", headers=bearer(admin))).json()
    assert len(paged["items"]) == 1 and paged["total"] == 2
    summary = (await client.get("/api/v1/alerts/summary", headers=bearer(admin))).json()
    assert summary == {"open": 2, "exceptions": 1}


async def test_detail_shows_the_evidence(
    client: AsyncClient, engineer: str, admin: str, vision: Vision
) -> None:
    tag, _ = await _console()
    await _far_visit(client, engineer, tag)
    [alert] = await _alerts()
    detail = (await client.get(f"/api/v1/alerts/{alert.id}", headers=bearer(admin))).json()
    visit = detail["visit"]
    assert visit["engineer"]["full_name"] and visit["distance_m"] == pytest.approx(2000, abs=1)
    assert any(r["rule"] == "geo_fence" and r["result"] == "fail" for r in visit["results"])
    assert visit["photos"][0]["kind"] == "VISIT_PHOTO"
    url = visit["photos"][0]["url"]
    assert url.startswith(f"/{get_settings().s3_bucket}/") and "X-Amz-Expires" in url  # same-origin
    assert detail["record"]["floor"] == "2" and detail["record"]["effective_radius_m"] == 100.0
    assert detail["actions"] == [
        "acknowledge", "assign", "approve_relocation", "resolve", "dismiss",
    ]  # fmt: skip


async def test_accept_change_updates_the_record_and_verifies_the_console(
    client: AsyncClient, engineer: str, admin: str, vision: Vision
) -> None:
    tag, asset_id = await _console()
    await _visit(client, engineer, _body(tag, await _photo(client, engineer), floor="3"))
    [alert] = await _alerts(asset_id=asset_id)
    resp = await client.post(f"/api/v1/alerts/{alert.id}/resolve", headers=bearer(admin),
                             json={"note": "Moved upstairs in October", "action": "accept_change"})  # fmt: skip
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert out["status"] == "RESOLVED" and out["resolution_note"] == "Moved upstairs in October"
    assert out["resolved_by"]["full_name"] and out["actions"] == []
    async with db.get_sessionmaker()() as s:
        asset = await s.get(Asset, asset_id)
    assert asset is not None and asset.floor == "3"
    assert asset.status == AssetStatus.VERIFIED and asset.last_verified_at is not None
    actions = await _actions()
    assert {"asset.updated", "alert.resolved", "asset.status_changed"} <= set(actions)


async def test_approve_relocation_moves_the_recorded_position(
    client: AsyncClient, engineer: str, admin: str, vision: Vision
) -> None:
    tag, asset_id = await _console()
    visit = await _far_visit(client, engineer, tag)
    alert = next(a for a in await _alerts(asset_id=asset_id))
    await client.post(f"/api/v1/alerts/{alert.id}/resolve", headers=bearer(admin),
                      json={"note": "Console moved to the new block", "action": "approve_relocation"})  # fmt: skip
    async with db.get_sessionmaker()() as s:
        asset = await s.get(Asset, asset_id)
        row = await s.get(Visit, uuid.UUID(visit["visit_id"]))
    assert asset is not None and row is not None
    assert (asset.baseline_lat, asset.baseline_lng) == (row.lat, row.lng)


async def test_console_stays_flagged_while_another_alert_is_open(
    client: AsyncClient, engineer: str, admin: str, vision: Vision
) -> None:
    tag, asset_id = await _console()
    await _visit(client, engineer, _body(tag, await _photo(client, engineer), floor="3",
                                         condition="DAMAGED"))  # fmt: skip
    first, second = await _alerts(asset_id=asset_id)
    await client.post(f"/api/v1/alerts/{first.id}/dismiss", headers=bearer(admin),
                      json={"note": "Known, logged with service"})  # fmt: skip
    async with db.get_sessionmaker()() as s:
        asset = await s.get(Asset, asset_id)
    assert asset is not None and asset.status == AssetStatus.NEEDS_REVIEW
    await client.post(f"/api/v1/alerts/{second.id}/resolve", headers=bearer(admin),
                      json={"note": "Confirmed with the hospital"})  # fmt: skip
    async with db.get_sessionmaker()() as s:
        asset = await s.get(Asset, asset_id)
    assert asset is not None and asset.status == AssetStatus.VERIFIED


async def test_acknowledge_assign_and_refusals(
    client: AsyncClient, engineer: str, admin: str, vision: Vision, make_user
) -> None:
    tag, _ = await _console()
    await _far_visit(client, engineer, tag)
    [alert] = await _alerts()
    url = f"/api/v1/alerts/{alert.id}"

    ack = (await client.post(f"{url}/acknowledge", headers=bearer(admin))).json()
    assert ack["status"] == "ACKNOWLEDGED" and "acknowledge" not in ack["actions"]

    other_admin = await make_user(Role.ADMIN)
    assigned = await client.post(f"{url}/assign", headers=bearer(admin),
                                 json={"assignee_id": str(other_admin.user.id)})  # fmt: skip
    assert assigned.json()["assignee"]["id"] == str(other_admin.user.id)
    engineer_account = await make_user(Role.ENGINEER)
    bad = await client.post(f"{url}/assign", headers=bearer(admin),
                            json={"assignee_id": str(engineer_account.user.id)})  # fmt: skip
    assert bad.status_code == 422
    unassigned = await client.post(
        f"{url}/assign", headers=bearer(admin), json={"assignee_id": None}
    )
    assert unassigned.json()["assignee"] is None

    short = await client.post(f"{url}/resolve", headers=bearer(admin), json={"note": "  ok "})
    assert short.status_code == 422
    wrong = await client.post(f"{url}/resolve", headers=bearer(admin),
                              json={"note": "Accept it", "action": "accept_change"})  # fmt: skip
    assert wrong.json()["error"]["code"] == "action_not_available"
    done = await client.post(f"{url}/dismiss", headers=bearer(admin), json={"note": "Test visit"})
    assert done.json()["status"] == "DISMISSED"
    again = await client.post(f"{url}/acknowledge", headers=bearer(admin))
    assert again.json()["error"]["code"] == "alert_closed"
    assert (
        await client.get(f"/api/v1/alerts/{uuid.uuid4()}", headers=bearer(admin))
    ).status_code == 404

    closed = (await client.get("/api/v1/alerts?status=DISMISSED", headers=bearer(admin))).json()
    assert closed["total"] == 1
    assert (await client.get("/api/v1/alerts", headers=bearer(admin))).json()["total"] == 0


async def test_viewers_read_only_and_field_staff_cannot_see_alerts(
    client: AsyncClient, engineer: str, vision: Vision, make_user
) -> None:
    tag, _ = await _console()
    await _far_visit(client, engineer, tag)
    [alert] = await _alerts()
    viewer = await login(client, await make_user(Role.VIEWER))
    detail = await client.get(f"/api/v1/alerts/{alert.id}", headers=bearer(viewer))
    assert detail.status_code == 200 and detail.json()["actions"] == []
    act = await client.post(f"/api/v1/alerts/{alert.id}/acknowledge", headers=bearer(viewer))
    assert act.status_code == 403
    assert (await client.get("/api/v1/alerts", headers=bearer(engineer))).status_code == 403
    async with db.get_sessionmaker()() as s:
        assert (await s.scalar(select(func.count(Alert.id)))) == 1
