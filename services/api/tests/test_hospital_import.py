"""Hospital master import (E12-12): check a CSV, then save reviewed rows."""

import logging

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core import db
from app.models import AuditLog, Hospital
from app.models.enums import HospitalStatus, Role
from app.modules.hospitals import importer
from tests.conftest import bearer, login

CHECK = "/api/v1/hospitals/import/check"
APPLY = "/api/v1/hospitals/import"


@pytest.fixture
async def admin(client: AsyncClient, make_user) -> str:  # type: ignore[no-untyped-def]
    return await login(client, await make_user(Role.ADMIN))


async def _hospital(name: str, city: str, **values: object) -> Hospital:
    async with db.get_sessionmaker()() as s:
        hospital = Hospital(name=name, city=city, **values)
        s.add(hospital)
        await s.commit()
        return hospital


async def _all() -> dict[str, Hospital]:
    async with db.get_sessionmaker()() as s:
        return {h.name: h for h in (await s.execute(select(Hospital))).scalars()}


FILE = (
    "﻿Hospital Name,City,State,PIN,Address,Region,Latitude,Longitude,Beds\r\n"
    'Ruby Hall Clinic,Pune,Maharashtra,411001,"40, Sassoon Road",West,18.5312,73.8772,750\r\n'
    "Jehangir Hospital,pune,,411001,Sassoon Road,West,,,350\r\n"
    "Sahyadri Hospital,Pune,,,Karve Road,West,,,\r\n"
    "\r\n"
    "Bad Pin Hospital,Pune,,4110,,,,,\r\n"
    "X,Pune,,,,,,,\r\n"
    "Half Position,Pune,,,,,18.5,,\r\n"
    "ruby hall clinic,PUNE,,,,,,,\r\n"
)


async def test_check_says_what_each_row_will_do(client: AsyncClient, admin: str) -> None:
    await _hospital("Jehangir Hospital", "Pune", address="Sassoon Road", region="West",
                    pincode="411001")  # fmt: skip
    await _hospital("Sahyadri Hospital", "Pune", status=HospitalStatus.PENDING_REVIEW)

    resp = await client.post(CHECK, json={"csv": FILE}, headers=bearer(admin))
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert out["ignored_columns"] == ["Beds"]
    assert out["counts"] == {"new": 1, "update": 1, "unchanged": 1, "error": 4}
    by_line = {r["line"]: r for r in out["rows"]}
    assert by_line[2]["action"] == "new"
    assert by_line[2]["row"]["address"] == "40, Sassoon Road"  # quoted comma kept
    assert by_line[2]["row"]["lat"] == 18.5312 and by_line[2]["row"]["pincode"] == "411001"
    assert by_line[3]["action"] == "unchanged"  # same name + city, ignoring case
    assert by_line[3]["has_position"] is False and by_line[2]["has_position"] is False
    assert by_line[4]["action"] == "update" and by_line[4]["changes"] == ["address", "region",
                                                                          "status"]  # fmt: skip
    assert 5 not in by_line  # blank line skipped
    assert by_line[6]["errors"] == ["pincode: should be 6 digits"]
    assert by_line[7]["errors"][0].startswith("name:")
    assert by_line[8]["errors"] == ["latitude and longitude go together"]
    assert by_line[9]["errors"] == ["same hospital as line 2"]
    assert by_line[9]["raw"] == {"name": "ruby hall clinic", "city": "PUNE"}


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("", "validation_error"),
        ("Hospital,State\r\nRuby,MH\r\n", "import_columns_missing"),
        ("   ", "validation_error"),
        ("\ufeff\r\n", "import_empty"),
    ],
)
async def test_unusable_files_are_explained(
    client: AsyncClient, admin: str, text: str, code: str
) -> None:
    resp = await client.post(CHECK, json={"csv": text}, headers=bearer(admin))
    assert resp.status_code == 422 and resp.json()["error"]["code"] == code


async def test_files_are_bounded(
    client: AsyncClient, admin: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(importer, "MAX_ROWS", 2)
    text = "name,city\r\n" + "".join(f"Hospital {i},Pune\r\n" for i in range(3))
    resp = await client.post(CHECK, json={"csv": text}, headers=bearer(admin))
    assert resp.json()["error"]["code"] == "import_too_many_rows"
    with pytest.raises(importer.ValidationFailedError, match="empty"):
        importer.parse("")


async def test_apply_creates_updates_and_audits_in_one_go(
    client: AsyncClient, admin: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="geo.hospitals.import")  # the log line runs too
    await _hospital("Jehangir Hospital", "Pune", address="Old address", region="West")
    pending = await _hospital("Sahyadri Hospital", "Pune", status=HospitalStatus.PENDING_REVIEW)
    rows = [
        {"line": 2, "name": "Ruby Hall Clinic", "city": "Pune", "pincode": "411001",
         "lat": 18.5312, "lng": 73.8772, "region": "West"},
        {"line": 3, "name": "Jehangir Hospital", "city": "pune", "address": "Sassoon Road"},
        {"line": 4, "name": "Sahyadri Hospital", "city": "Pune"},
    ]  # fmt: skip
    resp = await client.post(APPLY, json={"rows": rows}, headers=bearer(admin))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"created": 1, "updated": 2, "unchanged": 0}
    [line] = [r for r in caplog.records if r.getMessage() == "hospitals imported"]
    assert line.__dict__["rows_created"] == 1 and line.__dict__["rows_updated"] == 2

    hospitals = await _all()
    ruby = hospitals["Ruby Hall Clinic"]
    assert ruby.status == HospitalStatus.ACTIVE and ruby.lat == pytest.approx(18.5312)
    assert ruby.pincode == "411001"
    jehangir = hospitals["Jehangir Hospital"]
    assert jehangir.address == "Sassoon Road" and jehangir.region == "West"  # empty cell kept
    assert jehangir.city == "Pune"  # matched, not renamed
    assert hospitals["Sahyadri Hospital"].status == HospitalStatus.ACTIVE  # approved by the list

    async with db.get_sessionmaker()() as s:
        audits = list(
            (await s.execute(select(AuditLog).where(AuditLog.entity_type == "hospital"))).scalars()
        )
    assert sorted(a.action for a in audits) == ["hospital.created", "hospital.updated",
                                                "hospital.updated"]  # fmt: skip
    approval = next(a for a in audits if a.entity_id == str(pending.id))
    assert approval.before == {"status": "PENDING_REVIEW"}
    assert approval.after == {"status": "ACTIVE", "via": "import"}

    again = await client.post(APPLY, json={"rows": rows}, headers=bearer(admin))
    assert again.json() == {"created": 0, "updated": 0, "unchanged": 3}


async def test_apply_refuses_bad_or_repeated_rows(client: AsyncClient, admin: str) -> None:
    repeated = [{"line": 2, "name": "Ruby", "city": "Pune"},
                {"line": 5, "name": "RUBY", "city": "pune"}]  # fmt: skip
    resp = await client.post(APPLY, json={"rows": repeated}, headers=bearer(admin))
    assert resp.status_code == 422
    assert resp.json()["error"] == {**resp.json()["error"], "code": "import_duplicates",
                                    "details": {"lines": [2, 5]}}  # fmt: skip
    bad = await client.post(APPLY, json={"rows": [{"line": 2, "name": "Ruby", "city": "Pune",
                                                   "lat": 99, "lng": 73}]},
                            headers=bearer(admin))  # fmt: skip
    assert bad.status_code == 422
    assert await _all() == {}


@pytest.mark.parametrize("role", [Role.VIEWER, Role.ENGINEER, Role.SALES])
async def test_import_is_for_admins_only(client: AsyncClient, make_user, role: Role) -> None:  # type: ignore[no-untyped-def]
    token = await login(client, await make_user(role))
    check = await client.post(CHECK, json={"csv": "name,city\r\nA b,Pune\r\n"},
                              headers=bearer(token))  # fmt: skip
    assert check.status_code == 403
    apply = await client.post(APPLY, json={"rows": [{"line": 2, "name": "Ab", "city": "Pune"}]},
                              headers=bearer(token))  # fmt: skip
    assert apply.status_code == 403
