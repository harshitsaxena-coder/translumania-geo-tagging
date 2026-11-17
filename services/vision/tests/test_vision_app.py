from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.main import Settings, create_app

SECRET = "test-secret-0123456789abcdef0123456789"


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app(Settings(shared_secret=SECRET, log_level="WARNING"))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://vision") as c:
        yield c


async def test_health_is_public(client: AsyncClient) -> None:
    resp = await client.get("/healthz")
    assert resp.status_code == 200


async def test_requests_without_token_are_rejected(client: AsyncClient) -> None:
    assert (await client.get("/v1/ping")).status_code == 403
    assert (await client.get("/v1/ping", headers={"X-Internal-Token": "wrong"})).status_code == 403


async def test_valid_token_is_accepted_and_request_id_echoed(client: AsyncClient) -> None:
    resp = await client.get(
        "/v1/ping", headers={"X-Internal-Token": SECRET, "X-Request-ID": "req-123456"}
    )
    assert resp.status_code == 200
    assert resp.headers["x-request-id"] == "req-123456"


async def test_api_docs_are_not_exposed(client: AsyncClient) -> None:
    for path in ("/docs", "/openapi.json"):
        assert (await client.get(path, headers={"X-Internal-Token": SECRET})).status_code == 404


async def test_invalid_request_id_is_replaced(client: AsyncClient) -> None:
    resp = await client.get(
        "/v1/ping", headers={"X-Internal-Token": SECRET, "X-Request-ID": "x\ny"}
    )
    assert len(resp.headers["x-request-id"]) == 32


def test_production_requires_strong_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(environment="production")
    assert Settings(environment="production", shared_secret="s" * 40).environment == "production"
