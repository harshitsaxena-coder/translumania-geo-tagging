from starlette.requests import Request

from app.core.request_info import client_ip, user_agent


def _request(headers: dict[str, str], peer: str = "10.0.0.5") -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "headers": raw, "client": (peer, 1234)})


def test_uses_last_proxy_appended_address() -> None:
    # Client-supplied junk on the left is ignored; one trusted hop (nginx) appended the real IP.
    req = _request({"X-Forwarded-For": "6.6.6.6, 198.51.100.7"})
    assert client_ip(req) == "198.51.100.7"


def test_falls_back_to_socket_peer() -> None:
    assert client_ip(_request({})) == "10.0.0.5"


def test_invalid_address_is_discarded() -> None:
    assert client_ip(_request({"X-Forwarded-For": "not-an-ip"})) is None


def test_user_agent_is_truncated() -> None:
    assert len(user_agent(_request({"User-Agent": "x" * 1000})) or "") == 300
