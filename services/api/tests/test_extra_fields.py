"""Admin-defined extra questions on the field forms (E12-15)."""

import csv
import io
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select

from app.core import db
from app.core.config import get_settings
from app.core.deps import _vision
from app.core.errors import ValidationFailedError
from app.core.extra_fields import check_answers, labelled
from app.core.vision import VisionClient
from app.models import AppSetting, Asset, Visit
from app.models.enums import Role
from tests.conftest import bearer, login
from tests.test_registrations import Vision, _ready, _register
from tests.test_visits import _body, _console, _photo, _visit

pytestmark = pytest.mark.usefixtures("storage_ready")

QUESTIONS = [
    {"key": "power_backup", "label": "UPS connected", "type": "yes_no", "where": "both",
     "required": True},
    {"key": "room_temp", "label": "Room temperature (°C)", "type": "number", "where": "verification",
     "min": 10, "max": 40},
    {"key": "cath_lab", "label": "Cath lab", "type": "choice", "where": "registration",
     "options": ["Lab 1", "Lab 2"]},
    {"key": "contact", "label": "Lab contact name", "type": "text", "where": "registration"},
    {"key": "old_q", "label": "Retired question", "type": "text", "where": "both", "active": False},
]  # fmt: skip


@pytest.fixture
def vision(app) -> Iterator[Vision]:  # type: ignore[no-untyped-def]
    fake = Vision()
    client = VisionClient(get_settings(), transport=httpx.MockTransport(fake.handler))
    app.dependency_overrides[_vision] = lambda: client
    yield fake
    app.dependency_overrides.pop(_vision, None)


@pytest.fixture
async def admin(client: AsyncClient, make_user) -> str:  # type: ignore[no-untyped-def]
    return await login(client, await make_user(Role.ADMIN))


@pytest.fixture
async def questions(client: AsyncClient, admin: str) -> AsyncIterator[None]:
    resp = await client.put("/api/v1/settings", headers=bearer(admin),
                            json={"extra_fields": {"fields": QUESTIONS}})  # fmt: skip
    assert resp.status_code == 200, resp.text
    yield
    async with db.get_sessionmaker()() as s:
        await s.execute(delete(AppSetting).where(AppSetting.key == "extra_fields"))
        await s.commit()


# ---------------------------------------------------------------- definitions


async def test_admins_define_questions_and_field_staff_read_the_active_ones(
    client: AsyncClient, admin: str, questions: None, make_user
) -> None:  # type: ignore[no-untyped-def]
    out = (await client.get("/api/v1/settings", headers=bearer(admin))).json()
    assert [f["key"] for f in out["extra_fields"]["fields"]] == [q["key"] for q in QUESTIONS]
    engineer = await login(client, await make_user(Role.ENGINEER))
    verification = (await client.get("/api/v1/settings/extra-fields?form=verification",
                                     headers=bearer(engineer))).json()  # fmt: skip
    assert [f["key"] for f in verification] == ["power_backup", "room_temp"]  # inactive hidden
    registration = (await client.get("/api/v1/settings/extra-fields?form=registration",
                                     headers=bearer(engineer))).json()  # fmt: skip
    assert [f["key"] for f in registration] == ["power_backup", "cath_lab", "contact"]
    assert (await client.get("/api/v1/settings/extra-fields?form=x",
                             headers=bearer(engineer))).status_code == 422  # fmt: skip


@pytest.mark.parametrize(
    "fields",
    [
        [{"key": "a1", "label": "Lab", "type": "choice", "where": "both", "options": ["One"]}],
        [{"key": "a1", "label": "Temp", "type": "number", "where": "both", "min": 5, "max": 1}],
        [{"key": "a1", "label": "Note", "type": "text", "where": "both", "options": ["x"]}],
        [{"key": "Bad Key", "label": "Note", "type": "text", "where": "both"}],
        [{"key": "a1", "label": "Note", "type": "text", "where": "both"}] * 2,
        [{"key": f"q{i}", "label": "Note", "type": "text", "where": "both"} for i in range(16)],
    ],
)
async def test_impossible_question_definitions_are_refused(
    client: AsyncClient, admin: str, fields: list[dict[str, Any]]
) -> None:
    resp = await client.put("/api/v1/settings", headers=bearer(admin),
                            json={"extra_fields": {"fields": fields}})  # fmt: skip
    assert resp.status_code == 422


def test_answers_are_checked_against_the_definitions() -> None:
    defs = QUESTIONS
    assert check_answers(defs, "verification", {"power_backup": False, "room_temp": 22}) == {
        "power_backup": False, "room_temp": 22.0,
    }  # fmt: skip
    cases = [
        ({}, "UPS connected: required"),
        ({"power_backup": "yes"}, "UPS connected: should be yes or no"),
        ({"power_backup": True, "room_temp": 55}, "should be between 10 and 40"),
        ({"power_backup": True, "room_temp": True}, "should be a number"),
        ({"power_backup": True, "cath_lab": "Lab 1"}, "not on the form"),  # registration only
        ({"power_backup": True, "old_q": "x"}, "not on the form"),  # inactive
    ]
    for answers, message in cases:
        with pytest.raises(ValidationFailedError) as err:
            check_answers(defs, "verification", answers)
        assert message in str(err.value.details), (answers, err.value.details)
    with pytest.raises(ValidationFailedError, match="extra questions"):
        check_answers(defs, "registration", {"power_backup": True, "cath_lab": "Lab 9"})
    assert check_answers(defs, "registration", {"power_backup": True, "contact": "   "}) == {
        "power_backup": True,  # blank text = not answered
    }
    shown = labelled(defs, {"power_backup": True, "gone": "kept"})
    assert [(a.label, a.value) for a in shown] == [("UPS connected", True), ("gone", "kept")]


# ---------------------------------------------------------------- forms


async def test_registration_and_visit_store_answers_shown_with_labels(
    client: AsyncClient, admin: str, questions: None, make_user, vision: Vision
) -> None:  # type: ignore[no-untyped-def]
    sales = await login(client, await make_user(Role.SALES))
    body = await _ready(client, sales)
    missing = await _register(client, sales, body)
    assert missing.status_code == 422
    assert missing.json()["error"]["details"] == [
        {"field": "extra.power_backup", "message": "UPS connected: required"}
    ]
    body["extra"] = {"power_backup": True, "cath_lab": "Lab 2", "contact": "Dr Rao"}
    registered = await _register(client, sales, body)
    assert registered.status_code == 201, registered.text
    asset_id = registered.json()["asset"]["id"]
    async with db.get_sessionmaker()() as s:
        asset = await s.get(Asset, asset_id)
        assert asset is not None
        assert asset.extra == {"power_backup": True, "cath_lab": "Lab 2", "contact": "Dr Rao"}

    detail = (await client.get(f"/api/v1/assets/{asset_id}", headers=bearer(admin))).json()
    assert detail["extra"] == [
        {"key": "power_backup", "label": "UPS connected", "value": True},
        {"key": "cath_lab", "label": "Cath lab", "value": "Lab 2"},
        {"key": "contact", "label": "Lab contact name", "value": "Dr Rao"},
    ]

    engineer = await login(client, await make_user(Role.ENGINEER))
    tag, console = await _console()
    visit_body = _body(tag, await _photo(client, engineer))
    visit_body["extra"] = {"power_backup": False, "room_temp": 24.5}
    resp = await _visit(client, engineer, visit_body)
    assert resp.status_code == 201, resp.text
    async with db.get_sessionmaker()() as s:
        [visit] = (await s.execute(select(Visit).where(Visit.asset_id == console))).scalars()
        assert visit.extra == {"power_backup": False, "room_temp": 24.5}
    history = (await client.get(f"/api/v1/assets/{console}/visits", headers=bearer(admin))).json()
    assert history["items"][0]["extra"] == [
        {"key": "power_backup", "label": "UPS connected", "value": False},
        {"key": "room_temp", "label": "Room temperature (°C)", "value": 24.5},
    ]

    bad = _body(tag, await _photo(client, engineer))
    bad["extra"] = {"power_backup": True, "room_temp": 99}
    refused = await _visit(client, engineer, bad)
    assert refused.status_code == 422
    assert "between" in refused.json()["error"]["details"][0]["message"]

    exported = (await client.get("/api/v1/exports/visits.csv", headers=bearer(admin))).text
    rows = list(csv.DictReader(io.StringIO(exported.removeprefix("﻿"))))
    assert "UPS connected" in rows[0] and "Room temperature (°C)" in rows[0]
    verification = next(r for r in rows if r["Type"] == "Verification")
    assert verification["UPS connected"] == "No" and verification["Room temperature (°C)"] == "24.5"
    consoles = (await client.get("/api/v1/exports/consoles.csv", headers=bearer(admin))).text
    header = next(csv.reader(io.StringIO(consoles.removeprefix("﻿"))))
    assert header[-4:] == ["UPS connected", "Cath lab", "Lab contact name", "Retired question"]


async def test_forms_without_questions_still_work(
    client: AsyncClient, make_user, vision: Vision
) -> None:  # type: ignore[no-untyped-def]
    sales = await login(client, await make_user(Role.SALES))
    body = await _ready(client, sales)
    body["extra"] = {"anything": "x"}
    resp = await _register(client, sales, body)
    assert resp.status_code == 422  # no questions defined: nothing may be sent
    body.pop("extra")
    assert (await _register(client, sales, body)).status_code == 201
