"""Address lookup (E13-2): OpenStreetMap Nominatim, for the hospital import.

- Called only from the server (browsers never contact it; the CSP stays same-origin).
- At most one request per second per process (Nominatim's usage policy), with an identifying
  User-Agent; results, including "not found", are cached in ``geocode_cache``.
- Only hospital names and addresses are sent: never personal data.
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import get_logger
from app.models import GeocodeCache

logger = get_logger("geocode")

MIN_INTERVAL_S = 1.0
TIMEOUT_S = 10.0


class GeocoderUnavailableError(Exception):
    """Lookups are switched off or the service didn't answer; the caller may retry later."""


@dataclass(frozen=True, slots=True)
class GeocodeResult:
    found: bool
    lat: float | None
    lng: float | None
    display_name: str | None
    cached: bool


def normalise(query: str) -> str:
    return " ".join(query.split()).lower()


def query_key(query: str) -> str:
    return hashlib.sha256(normalise(query).encode()).hexdigest()


class Geocoder:
    """Rate-limited Nominatim client (one instance per process)."""

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self._url = settings.geocoder_url.rstrip("/")
        self._headers = {"User-Agent": settings.geocoder_user_agent, "Accept-Language": "en"}
        self._transport = transport
        self._lock = asyncio.Lock()
        self._last = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self._url)

    async def _search(self, query: str) -> list[dict[str, Any]]:
        async with self._lock:  # serialise and space requests ≥ 1 s apart
            wait = self._last + MIN_INTERVAL_S - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                async with httpx.AsyncClient(
                    timeout=TIMEOUT_S, transport=self._transport, headers=self._headers
                ) as client:
                    resp = await client.get(
                        f"{self._url}/search",
                        params={"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "in"},
                    )
            except httpx.HTTPError as exc:
                raise GeocoderUnavailableError(type(exc).__name__) from None
            finally:
                self._last = time.monotonic()
        if resp.status_code != 200:
            raise GeocoderUnavailableError(f"HTTP {resp.status_code}")
        data = resp.json()
        return data if isinstance(data, list) else []

    async def lookup(self, db: AsyncSession, query: str) -> GeocodeResult:
        """Cached lookup; caches misses too. Doesn't commit (the caller owns the transaction)."""
        if not self.enabled:
            raise GeocoderUnavailableError("disabled")
        key = query_key(query)
        hit = await db.get(GeocodeCache, key)
        if hit is not None:
            return GeocodeResult(hit.found, hit.lat, hit.lng, hit.display_name, cached=True)
        results = await self._search(" ".join(query.split()))
        first = results[0] if results else None
        row = GeocodeCache(
            query_key=key,
            query=" ".join(query.split())[:500],
            found=first is not None,
            lat=float(first["lat"]) if first else None,
            lng=float(first["lon"]) if first else None,
            display_name=str(first.get("display_name", ""))[:500] if first else None,
        )
        db.add(row)
        await db.flush()
        logger.info("geocoded", extra={"found": row.found, "cached": False})
        return GeocodeResult(row.found, row.lat, row.lng, row.display_name, cached=False)


_geocoders: dict[int, Geocoder] = {}


def get_geocoder(settings: Settings) -> Geocoder:
    """One geocoder per settings object, so the 1 request/second spacing is shared."""
    geocoder = _geocoders.get(id(settings))
    if geocoder is None:
        geocoder = _geocoders[id(settings)] = Geocoder(settings)
    return geocoder
