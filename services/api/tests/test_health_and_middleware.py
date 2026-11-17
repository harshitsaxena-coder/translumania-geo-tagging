from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.main import create_app


async def test_liveness(client: AsyncClient) -> None:
    resp = await client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_readiness_reports_database(client: AsyncClient) -> None:
    resp = await client.get("/readyz")
    assert resp.status_code == 200
    assert resp.json()["database"] == "up"


async def test_request_id_is_generated_and_security_headers_set(client: AsyncClient) -> None:
    resp = await client.get("/healthz")
    assert len(resp.headers["x-request-id"]) == 32
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["cache-control"] == "no-store"


async def test_valid_incoming_request_id_is_propagated(client: AsyncClient) -> None:
    resp = await client.get("/healthz", headers={"X-Request-ID": "abc-12345678"})
    assert resp.headers["x-request-id"] == "abc-12345678"


async def test_malicious_request_id_is_replaced(client: AsyncClient) -> None:
    resp = await client.get("/healthz", headers={"X-Request-ID": "bad\nid injected log line"})
    assert resp.headers["x-request-id"] != "bad\nid injected log line"
    assert len(resp.headers["x-request-id"]) == 32


async def test_unknown_route_uses_uniform_error_shape(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/does-not-exist")
    assert resp.status_code == 404
    body = resp.json()["error"]
    assert body["code"] == "not_found"
    assert body["request_id"] == resp.headers["x-request-id"]


async def test_cors_allows_configured_origin_only(client: AsyncClient) -> None:
    ok = await client.options(
        "/api/v1/auth/login",
        headers={"Origin": "https://admin.test", "Access-Control-Request-Method": "POST"},
    )
    assert ok.headers.get("access-control-allow-origin") == "https://admin.test"
    bad = await client.options(
        "/api/v1/auth/login",
        headers={"Origin": "https://evil.test", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in bad.headers


async def test_unexpected_errors_keep_request_id_and_headers() -> None:
    """A crash inside a route must still return the uniform body with the request ID, plus
    security and CORS headers, and must not escape to the server (no dropped connection)."""
    application = create_app(get_settings())

    async def boom() -> None:
        raise RuntimeError("database exploded")

    application.add_api_route("/api/v1/__boom", boom)
    transport = ASGITransport(app=application)  # raises if the exception escapes the app
    async with AsyncClient(transport=transport, base_url="https://api.test") as c:
        resp = await c.get("/api/v1/__boom", headers={"Origin": "https://admin.test"})
        again = await c.get("/healthz")

    assert resp.status_code == 500
    body = resp.json()["error"]
    assert body == {
        "code": "internal_error",
        "message": "An unexpected error occurred",
        "request_id": resp.headers["x-request-id"],
    }
    assert "database exploded" not in resp.text
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["access-control-allow-origin"] == "https://admin.test"
    assert again.status_code == 200
