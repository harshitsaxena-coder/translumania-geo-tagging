"""Maps (E13): console positions for the map, visit positions, and the address lookup (E13-2)."""

import time
import uuid
from collections.abc import Iterator

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.core import db
from app.core import geocode as geocode_module
from app.core.config import get_settings
from app.core.deps import _geocoder, _vision
from app.core.geocode import Geocoder
from app.core.vision import VisionClient
from app.models import Asset, GeocodeCache
from app.models.enums import AssetStatus, Role
from app.modules.assets import service as assets_service
from tests.conftest import bearer, login
from tests.test_visits import Vision, _body, _console, _photo, _visit

pytestmark = pytest.mark.usefixtures("storage_ready")


@pytest.fixture
async def admin(client: AsyncClient, make_user) -> str:  # type: ignore[no-untyped-def]
    return await login(client, await make_user(Role.ADMIN))


@pytest.fixture
def vision(app) -> Iterator[Vision]:  # type: ignore[no-untyped-def]
    fake = Vision()
    client = VisionClient(get_settings(), transport=httpx.MockTransport(fake.handler))
    app.dependency_overrides[_vision] = lambda: client
    yield fake
    app.dependency_overrides.pop(_vision, None)


# ---------------------------------------------------------------- map points


async def test_map_points_have_positions_status_and_filters(
    client: AsyncClient, admin: str
) -> None:
    _, placed = await _console()
    _, unplaced = await _console()
    _, retired = await _console(asset_status=AssetStatus.RETIRED)
    async with db.get_sessionmaker()() as s:
        asset = await s.get(Asset, unplaced)
        assert asset is not None
        asset.baseline_lat = asset.baseline_lng = None  # no recorded position: not on the map
        await s.commit()

    out = (await client.get("/api/v1/assets/map", headers=bearer(admin))).json()
    assert out["total"] == 1 and out["truncated"] is False
    [point] = out["items"]
    assert point["id"] == str(placed) and point["status"] == "PENDING_VERIFICATION"
    assert point["lat"] == pytest.approx(18.5204) and point["lng"] == pytest.approx(73.8567)
    assert point["hospital_name"].startswith("Ruby") and point["open_alerts"] == 0
    assert point["overdue"] is False

    only_retired = (
        await client.get("/api/v1/assets/map?status=RETIRED", headers=bearer(admin))
    ).json()
    assert [p["id"] for p in only_retired["items"]] == [str(retired)]
    none = (await client.get("/api/v1/assets/map?overdue=true", headers=bearer(admin))).json()
    assert none["items"] == []


async def test_map_is_capped_and_says_so(
    client: AsyncClient, admin: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for _ in range(3):
        await _console()
    monkeypatch.setattr(assets_service, "MAP_LIMIT", 2)
    out = (await client.get("/api/v1/assets/map", headers=bearer(admin))).json()
    assert len(out["items"]) == 2 and out["total"] == 3 and out["truncated"] is True


@pytest.mark.parametrize("role", [Role.ENGINEER, Role.SALES])
async def test_map_is_for_the_dashboard_only(client: AsyncClient, make_user, role: Role) -> None:  # type: ignore[no-untyped-def]
    token = await login(client, await make_user(role))
    assert (await client.get("/api/v1/assets/map", headers=bearer(token))).status_code == 403


async def test_visit_history_includes_where_the_visit_happened(
    client: AsyncClient, admin: str, make_user, vision: Vision
) -> None:
    engineer = await login(client, await make_user(Role.ENGINEER))
    tag, asset_id = await _console()
    await _visit(client, engineer, _body(tag, await _photo(client, engineer), metres_north=40))
    [visit] = (await client.get(f"/api/v1/assets/{asset_id}/visits", headers=bearer(admin))).json()[
        "items"
    ]
    assert visit["lat"] == pytest.approx(18.5204 + 40 / 111_194.9, abs=1e-6)
    assert visit["lng"] == pytest.approx(73.8567)


# ---------------------------------------------------------------- address lookup


class Nominatim:
    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status)
        if "nowhere" in request.url.params["q"]:
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=[{"lat": "18.5312", "lon": "73.8772",
                                          "display_name": "Ruby Hall Clinic, Sassoon Road, Pune"}])  # fmt: skip


@pytest.fixture
def nominatim(app) -> Iterator[Nominatim]:  # type: ignore[no-untyped-def]
    fake = Nominatim()
    geocoder = Geocoder(get_settings(), transport=httpx.MockTransport(fake.handler))
    app.dependency_overrides[_geocoder] = lambda: geocoder
    yield fake
    app.dependency_overrides.pop(_geocoder, None)


async def test_geocode_looks_up_once_then_uses_the_cache(
    client: AsyncClient, admin: str, nominatim: Nominatim
) -> None:
    body = {"query": "Ruby Hall Clinic,  Sassoon Road, Pune"}
    first = await client.post("/api/v1/hospitals/geocode", json=body, headers=bearer(admin))
    assert first.status_code == 200, first.text
    assert first.json() == {"found": True, "lat": 18.5312, "lng": 73.8772, "cached": False,
                            "display_name": "Ruby Hall Clinic, Sassoon Road, Pune"}  # fmt: skip
    [req] = nominatim.requests
    assert req.url.path == "/search"
    assert req.url.params["countrycodes"] == "in" and req.url.params["format"] == "jsonv2"
    assert req.url.params["q"] == "Ruby Hall Clinic, Sassoon Road, Pune"  # spaces tidied
    assert req.headers["user-agent"].startswith("GeoTagging/")

    again = await client.post("/api/v1/hospitals/geocode", headers=bearer(admin),
                              json={"query": "ruby hall clinic, sassoon road, pune"})  # fmt: skip
    assert again.json()["cached"] is True and len(nominatim.requests) == 1  # same address

    missing = await client.post("/api/v1/hospitals/geocode", headers=bearer(admin),
                                json={"query": "Hospital in nowhere"})  # fmt: skip
    assert missing.json() == {"found": False, "lat": None, "lng": None, "display_name": None,
                              "cached": False}  # fmt: skip
    await client.post("/api/v1/hospitals/geocode", headers=bearer(admin),
                      json={"query": "Hospital in nowhere"})  # fmt: skip
    assert len(nominatim.requests) == 2  # misses are cached too
    async with db.get_sessionmaker()() as s:
        assert await s.scalar(select(func.count()).select_from(GeocodeCache)) == 2


async def test_geocode_waits_a_second_between_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(geocode_module, "MIN_INTERVAL_S", 0.3)
    fake = Nominatim()
    geocoder = Geocoder(get_settings(), transport=httpx.MockTransport(fake.handler))
    async with db.get_sessionmaker()() as s:
        start = time.monotonic()
        await geocoder.lookup(s, f"Hospital A {uuid.uuid4().hex}")
        await geocoder.lookup(s, f"Hospital B {uuid.uuid4().hex}")
        await s.rollback()
    assert time.monotonic() - start >= 0.3
    assert len(fake.requests) == 2


@pytest.mark.parametrize("status", [429, 503])
async def test_geocoder_outage_is_a_clear_503(  # type: ignore[no-untyped-def]
    app, client: AsyncClient, admin: str, status: int
) -> None:
    fake = Nominatim(status=status)
    geocoder = Geocoder(get_settings(), transport=httpx.MockTransport(fake.handler))
    app.dependency_overrides[_geocoder] = lambda: geocoder
    try:
        resp = await client.post("/api/v1/hospitals/geocode", json={"query": "Ruby Hall, Pune"},
                                 headers=bearer(admin))  # fmt: skip
    finally:
        app.dependency_overrides.pop(_geocoder, None)
    assert resp.status_code == 503 and resp.json()["error"]["code"] == "geocoder_unavailable"
    async with db.get_sessionmaker()() as s:  # failures are not cached
        assert await s.scalar(select(func.count()).select_from(GeocodeCache)) == 0


async def test_geocoder_can_be_switched_off_and_is_admin_only(  # type: ignore[no-untyped-def]
    app, client: AsyncClient, admin: str, make_user
) -> None:
    off = Geocoder(get_settings().model_copy(update={"geocoder_url": ""}))
    app.dependency_overrides[_geocoder] = lambda: off
    try:
        resp = await client.post("/api/v1/hospitals/geocode", json={"query": "Ruby Hall, Pune"},
                                 headers=bearer(admin))  # fmt: skip
        assert resp.json()["error"]["code"] == "geocoder_unavailable"
        viewer = await login(client, await make_user(Role.VIEWER))
        denied = await client.post("/api/v1/hospitals/geocode", json={"query": "Ruby Hall, Pune"},
                                   headers=bearer(viewer))  # fmt: skip
        assert denied.status_code == 403
    finally:
        app.dependency_overrides.pop(_geocoder, None)


async def test_network_errors_become_unavailable() -> None:
    def down(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    geocoder = Geocoder(get_settings(), transport=httpx.MockTransport(down))
    async with db.get_sessionmaker()() as s:
        with pytest.raises(geocode_module.GeocoderUnavailableError, match="ConnectError"):
            await geocoder.lookup(s, "Ruby Hall, Pune")
