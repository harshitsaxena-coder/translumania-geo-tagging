"""Personal data (E14-6, DPDP): client viewers never receive staff email addresses or phone numbers.

Walks every GET operation a viewer may call (from the OpenAPI schema, so new endpoints are covered
automatically) with real data in place, and checks no response contains another person's email
or mobile number.
"""

import re
from collections.abc import Iterator

import httpx
import pytest
from httpx import AsyncClient

from app.core import db
from app.core.config import get_settings
from app.core.deps import _vision
from app.core.vision import VisionClient
from app.main import create_app
from app.models import Alert, User
from app.models.enums import AlertSeverity, AlertType, Role
from tests.conftest import bearer, login
from tests.test_visits import Vision, _body, _console, _photo, _visit

pytestmark = pytest.mark.usefixtures("storage_ready")

MOBILE = "+919812345678"
REQUIRED_QUERY = {"/api/v1/settings/extra-fields": "?form=verification"}


@pytest.fixture
def vision(app) -> Iterator[Vision]:  # type: ignore[no-untyped-def]
    fake = Vision()
    client = VisionClient(get_settings(), transport=httpx.MockTransport(fake.handler))
    app.dependency_overrides[_vision] = lambda: client
    yield fake
    app.dependency_overrides.pop(_vision, None)


async def test_viewers_never_see_staff_contact_details(
    client: AsyncClient, make_user, vision: Vision
) -> None:  # type: ignore[no-untyped-def]
    engineer = await make_user(Role.ENGINEER)
    async with db.get_sessionmaker()() as s:
        user = await s.get(User, engineer.user.id)
        assert user is not None
        user.mobile = MOBILE
        await s.commit()
    token = await login(client, engineer)
    tag, asset_id = await _console()
    far = await _visit(client, token, _body(tag, await _photo(client, token), 2000))
    assert far.status_code == 201, far.text
    async with db.get_sessionmaker()() as s:  # an alert about the engineer personally
        alert = Alert(type=AlertType.MULTIPLE_ANOMALIES, severity=AlertSeverity.EXCEPTION,
                      title="Repeated problems", message="3 exceptions", asset_id=asset_id,
                      subject_user_id=engineer.user.id)  # fmt: skip
        s.add(alert)
        await s.commit()
        alert_id = alert.id

    viewer = await login(client, await make_user(Role.VIEWER))
    ids = {"asset_id": str(asset_id), "alert_id": str(alert_id), "id": str(asset_id)}
    spec = create_app().openapi()
    checked = []
    for path, item in spec["paths"].items():
        if "get" not in item:
            continue
        names = re.findall(r"\{([^}]+)\}", path)
        if any(n not in ids for n in names):
            continue  # e.g. tag or user ids: covered by their own role tests
        url = re.sub(r"\{([^}]+)\}", lambda m: ids[m.group(1)], path)
        url += REQUIRED_QUERY.get(path, "")
        resp = await client.get(url, headers=bearer(viewer))
        if resp.status_code == 403:
            continue  # not for viewers at all (users, settings, …)
        assert resp.status_code == 200, f"{url}: {resp.status_code}"
        body = resp.text
        assert engineer.email not in body, f"{url} shows the engineer's email"
        assert MOBILE not in body and MOBILE[3:] not in body, f"{url} shows a phone number"
        checked.append(path)
    # The walk really covered the data-heavy endpoints.
    for expected in ("/api/v1/visits", "/api/v1/alerts/{alert_id}", "/api/v1/assets/{asset_id}",
                     "/api/v1/stats/engineers", "/api/v1/exports/visits.csv"):  # fmt: skip
        assert expected in checked
    assert (
        engineer.user.full_name in (await client.get("/api/v1/visits", headers=bearer(viewer))).text
    )  # names are shown (needed to read the records); contact details are not
