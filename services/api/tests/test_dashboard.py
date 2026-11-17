"""Dashboard data (E12 Pass A): consoles, console history/audit, edit/retire, visits list, stats."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core import db
from app.core.config import get_settings
from app.core.deps import _vision
from app.core.vision import VisionClient
from app.models import Alert, Asset, Hospital
from app.models.enums import AlertStatus, AssetStatus, Role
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


async def _set(asset_id: uuid.UUID, **values: Any) -> None:
    async with db.get_sessionmaker()() as s:
        asset = await s.get(Asset, asset_id)
        assert asset is not None
        for key, value in values.items():
            setattr(asset, key, value)
        await s.commit()


async def _get(client: AsyncClient, token: str, url: str) -> Any:
    resp = await client.get(url, headers=bearer(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---------------------------------------------------------------- consoles list


async def test_consoles_list_search_filters_and_sort(client: AsyncClient, admin: str) -> None:
    _, a = await _console()
    _, b = await _console()
    _, retired = await _console(asset_status=AssetStatus.RETIRED)
    await _set(a, serial_number="AAA-111", last_verified_at=datetime.now(UTC))
    await _set(b, serial_number="BBB-222", status=AssetStatus.EXCEPTION,
               last_visit_at=datetime.now(UTC) - timedelta(days=90))  # fmt: skip

    page = await _get(client, admin, "/api/v1/assets")
    assert [i["serial_number"] for i in page["items"]] == ["AAA-111", "BBB-222"]  # retired hidden
    first = page["items"][0]
    assert first["tag_code"].startswith("TG-") and first["hospital"]["city"] == "Pune"
    assert first["open_alerts"] == 0 and first["overdue"] is False
    assert page["items"][1]["overdue"] is True

    def serials(data: dict[str, Any]) -> list[str]:
        return [i["serial_number"] for i in data["items"]]

    assert serials(await _get(client, admin, "/api/v1/assets?sort=-serial")) == [
        "BBB-222",
        "AAA-111",
    ]
    assert serials(await _get(client, admin, "/api/v1/assets?status=EXCEPTION")) == ["BBB-222"]
    assert serials(await _get(client, admin, "/api/v1/assets?overdue=true")) == ["BBB-222"]
    assert serials(await _get(client, admin, "/api/v1/assets?overdue=false")) == ["AAA-111"]
    assert serials(await _get(client, admin, "/api/v1/assets?q=aaa")) == ["AAA-111"]
    only_retired = await _get(client, admin, "/api/v1/assets?status=RETIRED")
    assert [i["id"] for i in only_retired["items"]] == [str(retired)]
    paged = await _get(client, admin, "/api/v1/assets?limit=1&offset=1")
    assert paged["total"] == 2 and serials(paged) == ["BBB-222"]
    bad = await client.get("/api/v1/assets?sort=password", headers=bearer(admin))
    assert bad.status_code == 422 and bad.json()["error"]["details"][0]["field"] == "sort"


async def test_consoles_filter_by_region_and_hospital(client: AsyncClient, admin: str) -> None:
    _, west = await _console()
    _, north = await _console()
    async with db.get_sessionmaker()() as s:
        for asset_id, region in ((west, "West"), (north, "North")):
            asset = await s.get(Asset, asset_id)
            assert asset is not None and asset.hospital_id is not None
            hospital = await s.get(Hospital, asset.hospital_id)
            assert hospital is not None
            hospital.region = region
        await s.commit()
        west_hospital = (await s.get(Asset, west)).hospital_id  # type: ignore[union-attr]
    by_region = await _get(client, admin, "/api/v1/assets?region=West")
    assert [i["id"] for i in by_region["items"]] == [str(west)]
    by_hospital = await _get(client, admin, f"/api/v1/assets?hospital_id={west_hospital}")
    assert [i["id"] for i in by_hospital["items"]] == [str(west)]


async def test_alert_counts_and_sort_by_alerts(
    client: AsyncClient, admin: str, engineer: str, vision: Vision
) -> None:
    tag, flagged = await _console()
    _, quiet = await _console()
    await _visit(
        client, engineer, _body(tag, await _photo(client, engineer), 2000, condition="DAMAGED")
    )
    page = await _get(client, admin, "/api/v1/assets?sort=-alerts")
    assert page["items"][0]["id"] == str(flagged) and page["items"][0]["open_alerts"] == 2
    assert page["items"][1]["id"] == str(quiet) and page["items"][1]["open_alerts"] == 0


# ---------------------------------------------------------------- detail, history, audit


async def test_console_detail_history_and_audit(
    client: AsyncClient, admin: str, engineer: str, vision: Vision
) -> None:
    tag, asset_id = await _console()
    await _visit(client, engineer, _body(tag, await _photo(client, engineer), floor="3"))
    detail = await _get(client, admin, f"/api/v1/assets/{asset_id}")
    assert detail["serial_number"].startswith("SN") and detail["floor"] == "2"
    assert detail["effective_radius_m"] == 100.0 and detail["geofence_radius_m"] is None
    assert detail["visits_total"] == 1 and detail["open_alerts"] == 1
    assert (
        detail["tags"][0]["status"] == "ACTIVE" and detail["tag_code"] == detail["tags"][0]["code"]
    )
    assert detail["status"] == "NEEDS_REVIEW"

    history = await _get(client, admin, f"/api/v1/assets/{asset_id}/visits")
    [visit] = history["items"]
    assert visit["status"] == "NEEDS_REVIEW" and visit["floor"] == "3"
    assert visit["engineer"]["full_name"] and visit["entry_method"] == "NFC"
    assert visit["problems"] == [
        "Floor changed from 2 to 3. An administrator will confirm the change."
    ]
    assert (
        visit["photos"][0]["kind"] == "VISIT_PHOTO" and "X-Amz-Expires" in visit["photos"][0]["url"]
    )

    audit = await _get(client, admin, f"/api/v1/assets/{asset_id}/audit")
    actions = [e["action"] for e in audit["items"]]
    assert "asset.status_changed" in actions
    assert audit["items"][0]["actor"]["full_name"]

    for suffix in ("", "/visits", "/audit"):
        missing = await client.get(f"/api/v1/assets/{uuid.uuid4()}{suffix}", headers=bearer(admin))
        assert missing.json()["error"]["code"] == "asset_not_found"


async def test_admin_corrects_the_record(client: AsyncClient, admin: str) -> None:
    _, asset_id = await _console()
    async with db.get_sessionmaker()() as s:
        other = Hospital(name=f"Other {uuid.uuid4().hex[:6]}", city="Mumbai")
        s.add(other)
        await s.commit()
        other_id = other.id
    resp = await client.patch(
        f"/api/v1/assets/{asset_id}", headers=bearer(admin),
        json={"hospital_id": str(other_id), "floor": " 4 ", "room": "", "geofence_radius_m": 250},
    )  # fmt: skip
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert out["hospital"]["city"] == "Mumbai" and out["floor"] == "4" and out["room"] is None
    assert out["geofence_radius_m"] == 250 and out["effective_radius_m"] == 250.0
    assert out["exact_location"] == "Left of the door"  # not sent: unchanged
    audit = await _get(client, admin, f"/api/v1/assets/{asset_id}/audit")
    entry = next(e for e in audit["items"] if e["action"] == "asset.updated")
    assert entry["before"] == {"floor": "2", "geofence_radius_m": None,
                               "hospital_id": entry["before"]["hospital_id"], "room": "Cath Lab 1"}  # fmt: skip
    assert entry["after"]["via"] == "admin" and entry["after"]["floor"] == "4"

    same = await client.patch(
        f"/api/v1/assets/{asset_id}", headers=bearer(admin), json={"floor": "4"}
    )
    assert same.status_code == 200  # no change, no new audit entry
    again = await _get(client, admin, f"/api/v1/assets/{asset_id}/audit")
    assert [e["action"] for e in again["items"]].count("asset.updated") == 1

    for body, code in (({"hospital_id": str(uuid.uuid4())}, "hospital_not_found"),
                       ({"geofence_radius_m": 5}, "validation_error")):  # fmt: skip
        bad = await client.patch(f"/api/v1/assets/{asset_id}", headers=bearer(admin), json=body)
        assert bad.json()["error"]["code"] == code


async def test_retire_closes_alerts_and_stops_verification(
    client: AsyncClient, admin: str, engineer: str, vision: Vision
) -> None:
    tag, asset_id = await _console()
    await _visit(client, engineer, _body(tag, await _photo(client, engineer), 2000))
    resp = await client.post(f"/api/v1/assets/{asset_id}/retire", headers=bearer(admin),
                             json={"reason": "Returned to the manufacturer"})  # fmt: skip
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "RETIRED" and resp.json()["open_alerts"] == 0
    async with db.get_sessionmaker()() as s:
        alerts = list((await s.execute(select(Alert).where(Alert.asset_id == asset_id))).scalars())
    assert alerts and all(a.status == AlertStatus.DISMISSED for a in alerts)
    assert alerts[0].resolution_note == "Console retired: Returned to the manufacturer"

    visit = await _visit(client, engineer, _body(tag, await _photo(client, engineer)))
    assert visit.json()["error"]["code"] == "asset_retired"
    again = await client.post(f"/api/v1/assets/{asset_id}/retire", headers=bearer(admin),
                              json={"reason": "Twice"})  # fmt: skip
    assert again.json()["error"]["code"] == "asset_retired"
    edit = await client.patch(
        f"/api/v1/assets/{asset_id}", headers=bearer(admin), json={"floor": "1"}
    )
    assert edit.json()["error"]["code"] == "asset_retired"
    short = await client.post(f"/api/v1/assets/{uuid.uuid4()}/retire", headers=bearer(admin),
                              json={"reason": " a "})  # fmt: skip
    assert short.status_code == 422


@pytest.mark.parametrize("role", [Role.VIEWER, Role.ENGINEER, Role.SALES])
async def test_roles(client: AsyncClient, make_user, role: Role) -> None:  # type: ignore[no-untyped-def]
    _, asset_id = await _console()
    token = await login(client, await make_user(role))
    reads = [
        await client.get(url, headers=bearer(token))
        for url in ("/api/v1/assets", f"/api/v1/assets/{asset_id}", "/api/v1/visits",
                    "/api/v1/stats/overview", "/api/v1/stats/engineers")
    ]  # fmt: skip
    expected = 200 if role == Role.VIEWER else 403
    assert {r.status_code for r in reads} == {expected}
    write = await client.patch(
        f"/api/v1/assets/{asset_id}", headers=bearer(token), json={"floor": "9"}
    )
    assert write.status_code == 403
    retire = await client.post(f"/api/v1/assets/{asset_id}/retire", headers=bearer(token),
                               json={"reason": "Not allowed"})  # fmt: skip
    assert retire.status_code == 403


# ---------------------------------------------------------------- visits list


async def test_visits_list_filters(
    client: AsyncClient, admin: str, engineer: str, vision: Vision, make_user
) -> None:
    tag, asset_id = await _console()
    _, other_id = await _console()
    await _visit(client, engineer, _body(tag, await _photo(client, engineer)))
    await _visit(client, engineer, _body(tag, await _photo(client, engineer), 2000))
    manual = _fallback(
        other_id, await _photo(client, engineer), "MANUAL", manual_reason="Tag missing"
    )
    await _visit(client, engineer, manual)

    page = await _get(client, admin, "/api/v1/visits")
    assert page["total"] == 3
    assert [v["status"] for v in page["items"]] == [
        "NEEDS_REVIEW",
        "EXCEPTION",
        "VERIFIED",
    ]  # newest first
    assert page["items"][0]["manual_reason"] == "Tag missing"
    assert page["items"][1]["console"]["id"] == str(asset_id)
    assert page["items"][1]["photos"] == []  # list stays light; photos are in the console history

    async def count(params: str) -> int:
        return int((await _get(client, admin, f"/api/v1/visits?{params}"))["total"])

    assert await count("status=EXCEPTION") == 1
    assert await count("entry_method=MANUAL") == 1
    assert await count(f"asset_id={asset_id}") == 2
    assert await count("type=REGISTRATION") == 0
    today = datetime.now(UTC).date()
    assert await count(f"date_from={today}&date_to={today}") == 3
    assert await count(f"date_to={today - timedelta(days=1)}") == 0
    nobody = await make_user(Role.ENGINEER)
    assert await count(f"user_id={nobody.user.id}") == 0
    oldest_first = await _get(client, admin, "/api/v1/visits?sort=created")
    assert oldest_first["items"][0]["status"] == "VERIFIED"


# ---------------------------------------------------------------- stats


async def test_overview_and_engineer_stats(
    client: AsyncClient, admin: str, engineer: str, vision: Vision, make_user
) -> None:
    tag, asset_id = await _console()
    _, overdue_id = await _console()
    await _console(asset_status=AssetStatus.RETIRED)  # not counted
    await _set(overdue_id, last_visit_at=datetime.now(UTC) - timedelta(days=61))
    await _visit(client, engineer, _body(tag, await _photo(client, engineer)))  # verified
    await _visit(client, engineer, _body(tag, await _photo(client, engineer), 2000))  # exception
    manual = _fallback(
        asset_id, await _photo(client, engineer), "MANUAL", manual_reason="Tag missing"
    )
    await _visit(client, engineer, manual)  # needs review, without tag
    await make_user(Role.ENGINEER)  # idle engineer still listed

    stats = await _get(client, admin, "/api/v1/stats/overview")
    assert stats["consoles"] == 2
    assert sum(stats["by_status"].values()) == 2
    assert stats["overdue"] == 1 and stats["overdue_after_days"] == 60
    assert stats["verified_recently"] == 1 and stats["verified_recently_pct"] == 50.0
    assert stats["visits_7d"] == stats["visits_30d"] == 3
    assert stats["outcomes_30d"] == {"VERIFIED": 1, "EXCEPTION": 1, "NEEDS_REVIEW": 1}
    assert stats["without_tag_30d"] == 1 and stats["without_tag_pct_30d"] == 33.3
    assert stats["registrations_30d"] == 0
    assert (
        len(stats["recent_visits"]) == 3 and stats["recent_visits"][0]["entry_method"] == "MANUAL"
    )

    rows = await _get(client, admin, "/api/v1/stats/engineers")
    assert len(rows) == 2
    busiest = rows[0]
    assert (busiest["visits"], busiest["verified"], busiest["needs_review"], busiest["exceptions"],
            busiest["without_tag"]) == (3, 1, 1, 1, 1)  # fmt: skip
    assert busiest["last_visit_at"] is not None
    assert rows[1]["visits"] == 0 and rows[1]["last_visit_at"] is None
    bad = await client.get("/api/v1/stats/engineers?days=0", headers=bearer(admin))
    assert bad.status_code == 422


async def test_empty_overview(client: AsyncClient, admin: str) -> None:
    stats = await _get(client, admin, "/api/v1/stats/overview")
    assert stats["consoles"] == 0 and stats["verified_recently_pct"] == 0.0
    assert stats["without_tag_pct_30d"] == 0.0 and stats["recent_visits"] == []
