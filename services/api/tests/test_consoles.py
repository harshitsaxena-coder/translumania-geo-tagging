"""Fallback console lookup (E10-1, E10-2): by serial, by label photo, nearby; real Postgres."""

import uuid
from collections.abc import Iterator

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core import db
from app.core.config import get_settings
from app.core.deps import _vision
from app.core.vision import VisionClient
from app.models import Asset, AuditLog, Hospital, User
from app.models.enums import AssetStatus, Role
from app.modules.consoles.service import NEARBY_LIMIT
from tests.conftest import bearer, login
from tests.test_visits import Vision, _photo

pytestmark = pytest.mark.usefixtures("storage_ready")
PUNE = (18.5204, 73.8567)
M_PER_DEG_LAT = 111_194.9


@pytest.fixture
def vision(app) -> Iterator[Vision]:  # type: ignore[no-untyped-def]
    fake = Vision()
    client = VisionClient(get_settings(), transport=httpx.MockTransport(fake.handler))
    app.dependency_overrides[_vision] = lambda: client
    yield fake
    app.dependency_overrides.pop(_vision, None)


async def _console(
    serial: str | None = None,
    metres_north: float = 0,
    region: str | None = None,
    status: AssetStatus = AssetStatus.VERIFIED,
) -> Asset:
    async with db.get_sessionmaker()() as s:
        hospital = Hospital(name=f"H {uuid.uuid4().hex[:6]}", city="Pune", region=region)
        asset = Asset(serial_number=serial or f"SN{uuid.uuid4().hex[:8].upper()}",
                      ref_number="825D", status=status, hospital=hospital,
                      baseline_lat=PUNE[0] + metres_north / M_PER_DEG_LAT, baseline_lng=PUNE[1],
                      floor="2", room="Cath Lab 1")  # fmt: skip
        s.add_all([hospital, asset])
        await s.commit()
        return asset


async def _engineer(client: AsyncClient, make_user, region: str | None = None) -> str:  # type: ignore[no-untyped-def]
    account = await make_user(Role.ENGINEER)
    if region:
        async with db.get_sessionmaker()() as s:
            row = await s.get(User, account.user.id)
            assert row is not None
            row.region = region
            await s.commit()
    return await login(client, account)


async def _actions() -> list[str]:
    async with db.get_sessionmaker()() as s:
        return list((await s.execute(select(AuditLog.action))).scalars().all())


# ---------------------------------------------------------------- by serial


async def test_lookup_by_serial_tolerates_case_spaces_and_dashes(
    client: AsyncClient, make_user
) -> None:
    asset = await _console("AB-53941")
    token = await _engineer(client, make_user)
    for typed in ("AB-53941", "ab53941", "AB 53941"):
        resp = await client.get(f"/api/v1/consoles/by-serial/{typed}", headers=bearer(token))
        assert resp.status_code == 200, typed
        assert resp.json()["id"] == str(asset.id)
        assert resp.json()["hospital"]["city"] == "Pune"
        assert "baseline_lat" not in resp.json()  # minimal fields only
    assert (await _actions()).count("console.lookup") == 3


async def test_unknown_retired_or_malformed_serials_are_not_found(
    client: AsyncClient, make_user
) -> None:
    await _console("RET123", status=AssetStatus.RETIRED)
    token = await _engineer(client, make_user)
    for serial in ("NOPE999", "RET123", "a$b"):
        resp = await client.get(f"/api/v1/consoles/by-serial/{serial}", headers=bearer(token))
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "console_not_found"
    resp = await client.get("/api/v1/consoles/by-serial/NOPE999", headers=bearer(token))
    assert "Choose it from the nearby list" in resp.json()["error"]["message"]


@pytest.mark.parametrize("role", [Role.SALES, Role.VIEWER])
async def test_only_engineers_and_admins_look_up(
    client: AsyncClient, make_user, role: Role
) -> None:
    token = await login(client, await make_user(role))
    resp = await client.get("/api/v1/consoles/by-serial/ABC123", headers=bearer(token))
    assert resp.status_code == 403
    near = await client.get("/api/v1/consoles/nearby?lat=18.5&lng=73.8", headers=bearer(token))
    assert near.status_code == 403


# ---------------------------------------------------------------- identify by label photo


async def test_identify_reads_the_label_on_the_server(
    client: AsyncClient, make_user, vision: Vision
) -> None:
    serial = f"ID{uuid.uuid4().hex[:6].upper()}"
    asset = await _console(serial)
    token = await _engineer(client, make_user)
    vision.label_serial = serial
    image = await _photo(client, token, kind="LABEL_PHOTO")
    resp = await client.post("/api/v1/consoles/identify", json={"image_id": image},
                             headers=bearer(token))  # fmt: skip
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert out["serial"] == serial and out["serial_source"] == "barcode"
    assert out["console"]["id"] == str(asset.id)
    assert {"image.label_read", "console.lookup"} <= set(await _actions())


async def test_identify_reports_what_it_read_when_no_console_matches(
    client: AsyncClient, make_user, vision: Vision
) -> None:
    token = await _engineer(client, make_user)
    vision.label_serial = "UNREG42"
    image = await _photo(client, token, kind="LABEL_PHOTO")
    out = (await client.post("/api/v1/consoles/identify", json={"image_id": image},
                             headers=bearer(token))).json()  # fmt: skip
    assert out == {"serial": "UNREG42", "serial_source": "barcode", "console": None}

    vision.label_serial = None  # nothing readable
    blank = await _photo(client, token, kind="LABEL_PHOTO")
    out = (await client.post("/api/v1/consoles/identify", json={"image_id": blank},
                             headers=bearer(token))).json()  # fmt: skip
    assert out == {"serial": None, "serial_source": None, "console": None}


async def test_identify_needs_your_own_label_photo(
    client: AsyncClient, make_user, vision: Vision
) -> None:
    token = await _engineer(client, make_user)
    other = await _engineer(client, make_user)
    theirs = await _photo(client, other, kind="LABEL_PHOTO")
    resp = await client.post("/api/v1/consoles/identify", json={"image_id": theirs},
                             headers=bearer(token))  # fmt: skip
    assert resp.json()["error"]["code"] == "image_not_found"
    console_photo = await _photo(client, token)
    resp = await client.post("/api/v1/consoles/identify", json={"image_id": console_photo},
                             headers=bearer(token))  # fmt: skip
    assert resp.status_code == 422


# ---------------------------------------------------------------- nearby


async def test_nearby_lists_consoles_within_2_km_nearest_first(
    client: AsyncClient, make_user
) -> None:
    near = await _console(metres_north=300)
    nearest = await _console(metres_north=40)
    await _console(metres_north=2_500)  # outside the radius
    await _console(metres_north=100, status=AssetStatus.RETIRED)
    token = await _engineer(client, make_user)
    resp = await client.get(f"/api/v1/consoles/nearby?lat={PUNE[0]}&lng={PUNE[1]}",
                            headers=bearer(token))  # fmt: skip
    assert resp.status_code == 200
    out = resp.json()
    assert out["radius_m"] == 2000
    assert [c["id"] for c in out["items"]] == [str(nearest.id), str(near.id)]
    assert out["items"][0]["distance_m"] == pytest.approx(40, abs=1)
    assert "console.nearby" in await _actions()


async def test_nearby_is_limited_to_the_engineers_region(client: AsyncClient, make_user) -> None:
    west = await _console(metres_north=50, region="West")
    await _console(metres_north=60, region="North")
    open_hospital = await _console(metres_north=70)  # hospital without a region
    url = f"/api/v1/consoles/nearby?lat={PUNE[0]}&lng={PUNE[1]}"

    west_engineer = await _engineer(client, make_user, region="West")
    ids = [c["id"] for c in (await client.get(url, headers=bearer(west_engineer))).json()["items"]]
    assert ids == [str(west.id), str(open_hospital.id)]

    anywhere = await _engineer(client, make_user)  # no region: sees all
    items = (await client.get(url, headers=bearer(anywhere))).json()["items"]
    assert len(items) == 3


async def test_nearby_returns_at_most_20(client: AsyncClient, make_user) -> None:
    for i in range(NEARBY_LIMIT + 3):
        await _console(metres_north=10 * i)
    token = await _engineer(client, make_user)
    out = (await client.get(f"/api/v1/consoles/nearby?lat={PUNE[0]}&lng={PUNE[1]}",
                            headers=bearer(token))).json()  # fmt: skip
    assert len(out["items"]) == NEARBY_LIMIT


async def test_nearby_validates_coordinates(client: AsyncClient, make_user) -> None:
    token = await _engineer(client, make_user)
    resp = await client.get("/api/v1/consoles/nearby?lat=95&lng=73.8", headers=bearer(token))
    assert resp.status_code == 422
