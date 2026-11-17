"""CSV exports (E12-4): same filters as the lists, safe in spreadsheets, audited, bounded."""

import csv
import io
from collections.abc import Iterator
from datetime import UTC, datetime

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core import db
from app.core.config import get_settings
from app.core.deps import _vision
from app.core.vision import VisionClient
from app.models import Asset, AuditLog, Hospital
from app.models.enums import AssetStatus, Role
from app.modules.exports import service as exports
from app.modules.exports.csvfile import BOM, IST, cell, encode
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


def _parse(resp: httpx.Response) -> list[dict[str, str]]:
    assert resp.status_code == 200, resp.text
    assert resp.text.startswith(BOM)  # Excel reads UTF-8 only with the byte-order mark
    return list(csv.DictReader(io.StringIO(resp.text.removeprefix(BOM))))


async def _audits(action: str) -> list[AuditLog]:
    async with db.get_sessionmaker()() as s:
        return list(
            (
                await s.execute(
                    select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.id)
                )
            ).scalars()
        )


# ---------------------------------------------------------------- the CSV itself


def test_cells_are_safe_and_readable() -> None:
    assert cell('=HYPERLINK("http://x")') == '\'=HYPERLINK("http://x")'
    assert [cell(v) for v in ("+91", "-1", "@SUM(A1)", "\t=1")] == [
        "'+91",
        "'-1",
        "'@SUM(A1)",
        "'\t=1",
    ]
    assert cell(-12.5) == -12.5 and cell(3) == 3  # numbers stay numbers
    assert cell(True) == "Yes" and cell(None) == ""
    assert cell(datetime(2026, 11, 9, 4, 30, tzinfo=UTC)) == "2026-11-09 10:00"  # IST
    assert encode([["a", "b, c"]]) == 'a,"b, c"\r\n'


# ---------------------------------------------------------------- consoles


async def test_consoles_export_matches_the_list_and_is_audited(
    client: AsyncClient, admin: str
) -> None:
    _, asset_id = await _console()
    await _console(asset_status=AssetStatus.RETIRED)
    async with db.get_sessionmaker()() as s:
        asset = await s.get(Asset, asset_id)
        assert asset is not None
        hospital = await s.get(Hospital, asset.hospital_id)
        assert hospital is not None
        hospital.name = '=HYPERLINK("http://evil.example","Ruby")'  # typed by field staff
        await s.commit()

    resp = await client.get("/api/v1/exports/consoles.csv", headers=bearer(admin))
    [row] = _parse(resp)  # retired consoles are hidden, as in the list
    assert resp.headers["content-type"].startswith("text/csv")
    assert resp.headers["content-disposition"].startswith('attachment; filename="consoles-')
    assert resp.headers["cache-control"] == "no-store"
    assert row["Serial"] == asset.serial_number and row["REF"] == "825D"
    assert row["Status"] == "Pending verification" and row["City"] == "Pune"
    assert row["Hospital"].startswith("'=HYPERLINK")  # shown as text, never run as a formula
    assert row["Floor"] == "2" and row["Room"] == "Cath Lab 1" and row["Overdue"] == "No"
    assert float(row["Latitude"]) == pytest.approx(18.5204)

    [audit] = await _audits("export.consoles")
    assert audit.after == {"rows": 1, "filters": {}}

    only_retired = _parse(
        await client.get(
            "/api/v1/exports/consoles.csv?status=RETIRED&sort=-registered", headers=bearer(admin)
        )
    )
    assert [r["Status"] for r in only_retired] == ["Retired"]
    assert (await _audits("export.consoles"))[-1].after == {
        "rows": 1,
        "filters": {"status": "RETIRED", "sort": "-registered"},
    }


async def test_exports_stream_in_batches(
    client: AsyncClient, admin: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for _ in range(3):
        await _console()
    monkeypatch.setattr(exports, "BATCH", 2)
    rows = _parse(
        await client.get("/api/v1/exports/consoles.csv?sort=serial", headers=bearer(admin))
    )
    assert len(rows) == 3
    assert [r["Serial"] for r in rows] == sorted(r["Serial"] for r in rows)


async def test_too_large_exports_are_refused_clearly(
    client: AsyncClient, admin: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for _ in range(2):
        await _console()
    monkeypatch.setattr(exports, "EXPORT_LIMIT", 1)
    resp = await client.get("/api/v1/exports/consoles.csv", headers=bearer(admin))
    assert resp.status_code == 422
    error = resp.json()["error"]
    assert error["code"] == "export_too_large" and error["details"] == {"rows": 2, "limit": 1}
    assert await _audits("export.consoles") == []


# ---------------------------------------------------------------- visits and alerts


async def test_visits_and_alerts_exports(
    client: AsyncClient, admin: str, make_user, vision: Vision
) -> None:
    engineer_user = await make_user(Role.ENGINEER)
    engineer = await login(client, engineer_user)
    tag, _ = await _console()
    far = await _visit(client, engineer, _body(tag, await _photo(client, engineer), 2000))
    assert far.status_code == 201, far.text

    visits = _parse(
        await client.get("/api/v1/exports/visits.csv?type=VERIFICATION", headers=bearer(admin))
    )
    [visit] = visits
    assert visit["Type"] == "Verification" and visit["Outcome"] == "Exception"
    assert visit["Engineer"] == engineer_user.user.full_name and visit["Entry method"] == "Nfc"
    assert float(visit["Distance (m)"]) == pytest.approx(2000, rel=0.01)
    assert "2.0 km from where this console was registered" in visit["Problems"]
    assert visit["Date (IST)"].startswith(datetime.now(UTC).astimezone(IST).strftime("%Y-%m-%d"))
    none = _parse(
        await client.get(
            "/api/v1/exports/visits.csv?type=REGISTRATION&date_from=2020-01-01",
            headers=bearer(admin),
        )
    )
    assert none == []
    assert (await _audits("export.visits"))[-1].after == {
        "rows": 0,
        "filters": {"type": "REGISTRATION", "date_from": "2020-01-01"},
    }

    alerts = _parse(await client.get("/api/v1/exports/alerts.csv?q=SN", headers=bearer(admin)))
    assert [a["Title"] for a in alerts] == ["Location mismatch"]
    [alert] = alerts
    assert alert["Severity"] == "Exception" and alert["Status"] == "Open"
    assert alert["Engineer"] == engineer_user.user.full_name and alert["Occurrences"] == "1"
    closed = _parse(
        await client.get(
            "/api/v1/exports/alerts.csv?open_only=false&status=RESOLVED", headers=bearer(admin)
        )
    )
    assert closed == []
    assert (await _audits("export.alerts"))[-1].after["filters"] == {
        "status": "RESOLVED",
        "open_only": "False",
    }


@pytest.mark.parametrize("role", [Role.ENGINEER, Role.SALES])
async def test_exports_are_for_the_dashboard_only(
    client: AsyncClient, make_user, role: Role
) -> None:  # type: ignore[no-untyped-def]
    token = await login(client, await make_user(role))
    for name in ("consoles", "visits", "alerts"):
        resp = await client.get(f"/api/v1/exports/{name}.csv", headers=bearer(token))
        assert resp.status_code == 403


async def test_viewers_can_export(client: AsyncClient, make_user) -> None:  # type: ignore[no-untyped-def]
    viewer = await login(client, await make_user(Role.VIEWER))
    resp = await client.get("/api/v1/exports/alerts.csv", headers=bearer(viewer))
    assert _parse(resp) == []
