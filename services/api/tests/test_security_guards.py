"""Guards that keep future endpoints safe by default (E14-2).

1. Every endpoint requires a signed-in user, except a short, explicit public list.
2. Every text and list field a client can send (bodies and query strings) has a size limit, so
   no request can make the API store or process unbounded input.
"""

import re
from collections.abc import AsyncIterator
from typing import Any

from httpx import AsyncClient

from app.core.config import get_settings
from app.main import create_app

PUBLIC = {
    ("GET", "/healthz"),
    ("GET", "/readyz"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),  # refresh cookie, checked inside
    ("POST", "/api/v1/auth/logout"),  # refresh cookie, idempotent
}

# Formats that bound the length on their own.
_BOUNDED_FORMATS = {"uuid", "date", "date-time", "email", "binary"}
_ANY_ID = "00000000-0000-0000-0000-000000000000"


async def test_every_endpoint_requires_sign_in_except_the_public_ones(client: AsyncClient) -> None:
    """Calls every operation in the API schema without a token: all must answer 401."""
    spec = create_app().openapi()
    operations = [
        (method.upper(), path)
        for path, item in spec["paths"].items()
        for method in item
        if method in {"get", "post", "put", "patch", "delete"}
    ]
    assert len(operations) > 50  # the walk really saw the API
    open_ = []
    for method, path in operations:
        if (method, path) in PUBLIC:
            continue
        url = re.sub(r"\{[^}]+\}", _ANY_ID, path)
        resp = await client.request(method, url, json={})
        if resp.status_code != 401:
            open_.append(f"{method} {path} -> {resp.status_code}")
    assert open_ == [], "endpoints answering without sign-in:\n" + "\n".join(open_)
    assert set(operations) >= PUBLIC  # the public list is not stale


def _resolve(spec: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema:
        schema = spec["components"]["schemas"][schema["$ref"].split("/")[-1]]
    return schema


def _unbounded(
    spec: dict[str, Any], schema: dict[str, Any], where: str, seen: set[str]
) -> list[str]:
    if "$ref" in schema:
        name = schema["$ref"].split("/")[-1]
        if name in seen:
            return []
        seen = seen | {name}
    schema = _resolve(spec, schema)
    out: list[str] = []
    for key in ("anyOf", "oneOf", "allOf"):
        for sub in schema.get(key, []):
            out += _unbounded(spec, sub, where, seen)
    kind = schema.get("type")
    if kind == "string" and not (
        "maxLength" in schema
        or "enum" in schema
        or "const" in schema
        or schema.get("format") in _BOUNDED_FORMATS
        or str(schema.get("pattern", "")).endswith("$")  # anchored pattern of fixed shape
    ):
        out.append(f"{where}: text without maxLength")
    if kind == "array":
        if "maxItems" not in schema:
            out.append(f"{where}: list without maxItems")
        out += _unbounded(spec, schema.get("items", {}), f"{where}[]", seen)
    if kind == "object" or "properties" in schema:
        for name, prop in schema.get("properties", {}).items():
            out += _unbounded(spec, prop, f"{where}.{name}", seen)
        extra = schema.get("additionalProperties")
        if isinstance(extra, dict) and extra:
            out += _unbounded(spec, extra, f"{where}.*", seen)
    return out


def test_every_client_supplied_text_and_list_is_bounded() -> None:
    spec = create_app().openapi()
    problems: list[str] = []
    for path, item in spec["paths"].items():
        for method, op in item.items():
            where = f"{method.upper()} {path}"
            for param in op.get("parameters", []):
                if param["in"] in ("query", "path"):
                    problems += _unbounded(
                        spec, param["schema"], f"{where} ?{param['name']}", set()
                    )
            body = op.get("requestBody", {}).get("content", {})
            for media in body.values():
                problems += _unbounded(spec, media["schema"], f"{where} body", set())
    assert problems == [], "\n".join(sorted(set(problems)))


async def test_oversized_bodies_are_refused_even_without_the_gateway(client: AsyncClient) -> None:
    limit = get_settings().max_request_bytes
    big = b'{"email": "' + b"a" * limit + b'", "password": "x"}'
    declared = await client.post("/api/v1/auth/login", content=big,
                                 headers={"content-type": "application/json"})  # fmt: skip
    assert declared.status_code == 413
    assert declared.json()["error"]["code"] == "request_too_large"

    async def chunks() -> AsyncIterator[bytes]:  # no Content-Length: counted while streaming
        yield b'{"email": "'
        for _ in range(limit // 65_536 + 2):
            yield b"a" * 65_536
        yield b'"}'

    streamed = await client.post("/api/v1/auth/login", content=chunks(),
                                 headers={"content-type": "application/json"})  # fmt: skip
    assert streamed.status_code == 413
    assert streamed.json()["error"]["code"] == "request_too_large"

    bad = await client.post("/api/v1/auth/login", content=b"{}",
                            headers={"content-type": "application/json",
                                     "content-length": "abc"})  # fmt: skip
    assert bad.status_code in (400, 413)

    fine = await client.post("/api/v1/auth/login", json={"email": "a@b.co", "password": "x"})
    assert fine.status_code == 401  # normal sizes pass through
