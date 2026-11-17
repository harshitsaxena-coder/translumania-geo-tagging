"""Hospitals (E8-5): picker search, nearest-first, field-created pending hospitals, approval."""

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core import db
from app.models import AuditLog, Hospital
from app.models.enums import HospitalStatus, Role
from tests.conftest import bearer, login

HOSPITALS = "/api/v1/hospitals"
PUNE = (18.5204, 73.8567)


async def _seed() -> None:
    async with db.get_sessionmaker()() as s:
        s.add_all(
            [
                Hospital(name="Ruby Hall Clinic", city="Pune", lat=18.5310, lng=73.8770),
                Hospital(name="Lilavati Hospital", city="Mumbai", lat=19.0510, lng=72.8290),
                Hospital(name="AIIMS", city="New Delhi", lat=28.5672, lng=77.2100),
                Hospital(name="No Coordinates Hospital", city="Pune"),
                Hospital(name="Someone Else's Pending", city="Pune",
                         status=HospitalStatus.PENDING_REVIEW),
            ]
        )  # fmt: skip
        await s.commit()


async def _token(client: AsyncClient, make_user, role: Role) -> str:  # type: ignore[no-untyped-def]
    return await login(client, await make_user(role))


async def test_nearest_first_with_distances(client: AsyncClient, make_user) -> None:
    await _seed()
    token = await _token(client, make_user, Role.SALES)
    resp = await client.get(
        HOSPITALS, params={"lat": PUNE[0], "lng": PUNE[1]}, headers=bearer(token)
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert [h["name"] for h in items] == [
        "Ruby Hall Clinic", "Lilavati Hospital", "AIIMS", "No Coordinates Hospital",
    ]  # fmt: skip
    assert items[0]["distance_m"] < 3_000
    # Pune centre → Lilavati (Bandra): ~122 km great-circle.
    assert 115_000 < items[1]["distance_m"] < 130_000
    assert items[3]["distance_m"] is None  # no coordinates: listed last
    assert all(h["status"] == "ACTIVE" for h in items)  # others' pending hospitals hidden


async def test_search_by_name_or_city(client: AsyncClient, make_user) -> None:
    await _seed()
    token = await _token(client, make_user, Role.ENGINEER)
    by_city = (await client.get(HOSPITALS, params={"q": "mumbai"}, headers=bearer(token))).json()
    assert [h["name"] for h in by_city["items"]] == ["Lilavati Hospital"]
    by_name = (await client.get(HOSPITALS, params={"q": "RUBY"}, headers=bearer(token))).json()
    assert by_name["total"] == 1
    wildcard = (await client.get(HOSPITALS, params={"q": "%"}, headers=bearer(token))).json()
    assert wildcard["total"] == 0


async def test_sales_adds_a_missing_hospital_for_review(client: AsyncClient, make_user) -> None:
    sales = await _token(client, make_user, Role.SALES)
    resp = await client.post(
        HOSPITALS,
        json={"name": " Sahyadri Hospital ", "city": "Pune", "lat": 18.51, "lng": 73.84},
        headers=bearer(sales),
    )
    assert resp.status_code == 201, resp.text
    created = resp.json()
    assert created["status"] == "PENDING_REVIEW" and created["name"] == "Sahyadri Hospital"

    # Visible to its creator (to finish the registration), not to other field staff.
    mine = (await client.get(HOSPITALS, params={"q": "sahyadri"}, headers=bearer(sales))).json()
    assert mine["total"] == 1
    other = await _token(client, make_user, Role.SALES)
    theirs = (await client.get(HOSPITALS, params={"q": "sahyadri"}, headers=bearer(other))).json()
    assert theirs["total"] == 0

    admin = await _token(client, make_user, Role.ADMIN)
    pending = (
        await client.get(HOSPITALS, params={"status": "PENDING_REVIEW"}, headers=bearer(admin))
    ).json()
    assert [h["id"] for h in pending["items"]] == [created["id"]]

    async with db.get_sessionmaker()() as s:
        actions = (await s.execute(select(AuditLog.action))).scalars().all()
    assert "hospital.created" in actions


async def test_duplicate_returns_the_existing_hospital(client: AsyncClient, make_user) -> None:
    await _seed()
    sales = await _token(client, make_user, Role.SALES)
    resp = await client.post(
        HOSPITALS, json={"name": "ruby hall clinic", "city": "PUNE"}, headers=bearer(sales)
    )
    assert resp.status_code == 409
    error = resp.json()["error"]
    assert error["code"] == "hospital_exists"
    assert error["details"]["hospital"]["name"] == "Ruby Hall Clinic"  # the app selects it


async def test_coordinates_come_in_pairs(client: AsyncClient, make_user) -> None:
    sales = await _token(client, make_user, Role.SALES)
    resp = await client.post(
        HOSPITALS, json={"name": "Half Coordinates", "city": "Pune", "lat": 18.5},
        headers=bearer(sales),
    )  # fmt: skip
    assert resp.json()["lat"] is None and resp.json()["lng"] is None
    bad = await client.post(
        HOSPITALS, json={"name": "Bad", "city": "Pune", "lat": 95, "lng": 73}, headers=bearer(sales)
    )
    assert bad.status_code == 422


async def test_admin_creates_active_and_approves_pending(client: AsyncClient, make_user) -> None:
    admin = await _token(client, make_user, Role.ADMIN)
    active = (
        await client.post(HOSPITALS, json={"name": "KEM", "city": "Mumbai"}, headers=bearer(admin))
    ).json()
    assert active["status"] == "ACTIVE"

    sales = await _token(client, make_user, Role.SALES)
    pending = (
        await client.post(
            HOSPITALS, json={"name": "Jehangir", "city": "Pune"}, headers=bearer(sales)
        )
    ).json()
    resp = await client.patch(
        f"{HOSPITALS}/{pending['id']}",
        json={"status": "ACTIVE", "address": "32 Sassoon Rd", "lat": 18.53, "lng": 73.87},
        headers=bearer(admin),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "ACTIVE" and resp.json()["address"] == "32 Sassoon Rd"
    async with db.get_sessionmaker()() as s:
        entry = (
            await s.execute(select(AuditLog).where(AuditLog.action == "hospital.approved"))
        ).scalar_one()
    assert entry.before == {"status": "PENDING_REVIEW", "address": None, "lat": None, "lng": None}

    cleared = await client.patch(
        f"{HOSPITALS}/{pending['id']}", json={"address": None, "lat": 18.6}, headers=bearer(admin)
    )
    assert cleared.json()["address"] is None
    assert cleared.json()["lat"] == 18.6 and cleared.json()["lng"] == 73.87

    clash = await client.patch(
        f"{HOSPITALS}/{pending['id']}", json={"name": "KEM", "city": "Mumbai"},
        headers=bearer(admin),
    )  # fmt: skip
    assert clash.status_code == 409
    missing = await client.patch(
        f"{HOSPITALS}/00000000-0000-0000-0000-000000000000", json={"status": "ACTIVE"},
        headers=bearer(admin),
    )  # fmt: skip
    assert missing.status_code == 404


@pytest.mark.parametrize(("role", "create", "update"), [
    (Role.VIEWER, 403, 403), (Role.SALES, 201, 403), (Role.ENGINEER, 201, 403),
])  # fmt: skip
async def test_permissions(client: AsyncClient, make_user, role, create, update) -> None:  # type: ignore[no-untyped-def]
    await _seed()
    token = await _token(client, make_user, role)
    assert (await client.get(HOSPITALS, headers=bearer(token))).status_code == 200
    made = await client.post(
        HOSPITALS, json={"name": f"New {role.value}", "city": "Pune"}, headers=bearer(token)
    )
    assert made.status_code == create
    async with db.get_sessionmaker()() as s:
        any_id = (await s.execute(select(Hospital.id).limit(1))).scalar_one()
    patched = await client.patch(
        f"{HOSPITALS}/{any_id}", json={"status": "ACTIVE"}, headers=bearer(token)
    )
    assert patched.status_code == update
    assert (await client.get(HOSPITALS)).status_code == 401
