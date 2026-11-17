"""Client for the internal vision service (barcode, OCR, image quality).

The vision service is reachable only on the private network and requires the shared secret in
``X-Internal-Token``. The request ID is forwarded so one user action can be traced across both
services' logs.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx
from pydantic import BaseModel

from app.core.config import Settings
from app.core.logging import get_logger, request_id_var

logger = get_logger("vision")


class VisionUnavailableError(Exception):
    """Vision service unreachable, timed out or failed (retryable)."""


class VisionRejectedError(Exception):
    """Vision service refused the image (not a valid image, too large)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class QualityReport(BaseModel):
    sha256: str
    size_bytes: int
    format: str
    width: int
    height: int
    blur_score: float
    brightness: float
    phash: str
    exif_taken_at: datetime | None


class LabelReading(BaseModel):
    """Vision /v1/label response (kept as returned; stored on the image for E8-4)."""

    serial: dict[str, Any]
    ref: dict[str, Any]
    mfg_date: dict[str, Any]
    barcode_strategy: str | None
    boxes: list[dict[str, Any]]
    timings_ms: dict[str, float]


class VisionClient:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self._client = httpx.AsyncClient(
            base_url=settings.vision_url,
            timeout=httpx.Timeout(30.0, connect=3.0),  # OCR ~1-2 s; headroom for a busy service
            transport=transport,
        )
        self._token = settings.vision_shared_secret.get_secret_value()

    async def _post(
        self, path: str, image: bytes, content_type: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        headers = {"X-Internal-Token": self._token, "Content-Type": content_type}
        request_id = request_id_var.get()
        if request_id:
            headers["X-Request-ID"] = request_id
        try:
            resp = await self._client.post(path, content=image, headers=headers, params=params)
        except httpx.HTTPError as exc:
            logger.warning("vision unreachable", extra={"error_type": type(exc).__name__})
            raise VisionUnavailableError from exc
        if resp.status_code in (413, 422):
            error = resp.json().get("error", {})
            raise VisionRejectedError(error.get("code", "invalid_image"), error.get("message", ""))
        if resp.status_code != 200:
            logger.warning("vision error", extra={"status": resp.status_code, "path": path})
            raise VisionUnavailableError(f"vision returned {resp.status_code}")
        body: dict[str, Any] = resp.json()
        return body

    async def quality(self, image: bytes, content_type: str) -> QualityReport:
        return QualityReport.model_validate(await self._post("/v1/quality", image, content_type))

    async def label(self, image: bytes, content_type: str, allowed_refs: list[str]) -> LabelReading:
        body = await self._post(
            "/v1/label", image, content_type, params={"allowed_ref": allowed_refs}
        )
        return LabelReading.model_validate(body)

    async def aclose(self) -> None:
        await self._client.aclose()


_clients: dict[int, VisionClient] = {}


def get_vision(settings: Settings) -> VisionClient:
    client = _clients.get(id(settings))
    if client is None:
        client = _clients[id(settings)] = VisionClient(settings)
    return client
