"""Client metadata extracted safely from the request."""

from __future__ import annotations

import ipaddress

from fastapi import Request

from app.core.config import get_settings


def client_ip(request: Request) -> str | None:
    """Real client IP behind ``trusted_proxy_hops`` reverse proxies (nginx).

    Only the last N entries of X-Forwarded-For are trusted — those were appended by our own
    proxies. Anything further left is client-controlled and ignored. Invalid values are
    discarded so they can never reach the INET column or the logs.
    """
    hops = get_settings().trusted_proxy_hops
    candidate: str | None = None
    forwarded = request.headers.get("x-forwarded-for")
    if hops and forwarded:
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if len(parts) >= hops:
            candidate = parts[-hops]
    if candidate is None and request.client:
        candidate = request.client.host
    try:
        return str(ipaddress.ip_address(candidate)) if candidate else None
    except ValueError:
        return None


def user_agent(request: Request) -> str | None:
    ua = request.headers.get("user-agent")
    return ua[:300] if ua else None
