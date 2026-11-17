"""Vision service (internal only).

Reachable only from the API over the private network, never through the public gateway.
Every non-health request must carry the shared secret in ``X-Internal-Token``; comparison is
constant-time. Images are sent as the raw request body (``Content-Type: image/*``), capped at
``max_image_bytes`` while streaming, and decoded defensively (see ``imaging.py``).
"""

from __future__ import annotations

import hmac
import json
import logging
import re
import sys
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated, Any

import anyio
import cv2
import numpy as np
from fastapi import FastAPI, Query, Request, Response
from fastapi.responses import JSONResponse
from PIL import Image
from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app import barcode, label, ocr, quality
from app.imaging import DecodedImage, InvalidImageError, decode

_PUBLIC_PATHS = frozenset({"/healthz"})
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GEO_VISION_", env_file=".env", extra="ignore")

    environment: str = "local"
    log_level: str = "INFO"
    shared_secret: SecretStr = SecretStr("local-dev-vision-secret-0123456789abcdef")
    max_image_bytes: int = 8 * 1024 * 1024
    # OCR is CPU-bound: threads per OCR job, and how many jobs may run at once.
    ocr_threads: int = Field(default=2, ge=1, le=16)
    ocr_concurrency: int = Field(default=2, ge=1, le=16)
    warmup: bool = True  # load + run the OCR models once at startup (first call is ~2 s)

    @model_validator(mode="after")
    def _require_strong_secret(self) -> Settings:
        secret = self.shared_secret.get_secret_value()
        if self.environment in {"staging", "production"} and (
            len(secret) < 32 or "local-dev" in secret
        ):
            raise ValueError("GEO_VISION_SHARED_SECRET must be a random value of 32+ characters")
        return self


class QualityOut(BaseModel):
    sha256: str
    size_bytes: int
    format: str
    width: int
    height: int
    blur_score: float
    brightness: float
    phash: str  # 16 hex chars (unsigned 64-bit)
    exif_taken_at: datetime | None


class DecodeOut(BaseModel):
    serial: str | None
    strategy: str | None  # which attempt succeeded (multi-scale / SN crop)


class OcrBox(BaseModel):
    text: str
    score: float
    box: list[tuple[float, float]]


class FieldOut(BaseModel):
    value: str | None
    raw: str | None
    confidence: float


class RefOut(FieldOut):
    allowed: bool  # value is one of the allowed model numbers sent by the API


class SerialOut(BaseModel):
    value: str | None
    source: str | None  # "barcode" (exact) | "ocr" (fallback) | None
    barcode: str | None
    ocr: str | None
    match: bool | None  # barcode and OCR agree (None when one of them is missing)
    confidence: float


class OcrOut(BaseModel):
    ref: RefOut
    serial: FieldOut
    mfg_date: FieldOut
    boxes: list[OcrBox]


class LabelOut(BaseModel):
    serial: SerialOut
    ref: RefOut
    mfg_date: FieldOut
    barcode_strategy: str | None
    boxes: list[OcrBox]
    timings_ms: dict[str, float]


def _field(f: label.Field) -> FieldOut:
    return FieldOut(value=f.value, raw=f.raw, confidence=round(f.confidence, 3))


def _ocr_input(image: DecodedImage) -> np.ndarray[Any, np.dtype[np.uint8]]:
    rgb = image.pil
    if max(rgb.size) > 2000:  # OCR works at <= 2000 px anyway; skip the extra pixels early
        rgb = rgb.copy()
        rgb.thumbnail((2000, 2000), Image.Resampling.LANCZOS)
    bgr = cv2.cvtColor(np.asarray(rgb, dtype=np.uint8), cv2.COLOR_RGB2BGR)
    return np.asarray(bgr, dtype=np.uint8)


def reconcile_serial(from_barcode: str | None, from_ocr: label.Field) -> SerialOut:
    """The barcode is exact; OCR is the fallback and the cross-check (task E5-3)."""
    ocr_value = from_ocr.value
    match = None
    if from_barcode and ocr_value:
        match = from_barcode.strip().upper() == ocr_value.strip().upper()
    if from_barcode:
        return SerialOut(value=from_barcode, source="barcode", barcode=from_barcode,
                         ocr=ocr_value, match=match, confidence=1.0)  # fmt: skip
    if ocr_value:
        return SerialOut(value=ocr_value, source="ocr", barcode=None, ocr=ocr_value,
                         match=None, confidence=round(from_ocr.confidence, 3))  # fmt: skip
    return SerialOut(value=None, source=None, barcode=None, ocr=None, match=None, confidence=0.0)


class _TooLarge(Exception):
    pass


async def _read_image(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise _TooLarge
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise _TooLarge
        chunks.append(chunk)
    return b"".join(chunks)


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status)


@lru_cache
def get_settings() -> Settings:
    return Settings()


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        payload.update(getattr(record, "fields", {}))
        return json.dumps(payload, default=str)


def _configure_logging(level: str) -> logging.Logger:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_JsonFormatter())
    logging.getLogger().handlers[:] = [handler]
    logging.getLogger().setLevel(level.upper())
    logging.getLogger("uvicorn.access").disabled = True
    return logging.getLogger("geo.vision")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logger = _configure_logging(settings.log_level)
    expected_token = settings.shared_secret.get_secret_value().encode()
    ocr_slots = anyio.CapacityLimiter(settings.ocr_concurrency)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if settings.warmup:
            started = time.perf_counter()
            await anyio.to_thread.run_sync(ocr.warm_up, settings.ocr_threads)
            logger.info(
                "ocr warmed up",
                extra={"fields": {"ms": round((time.perf_counter() - started) * 1000)}},
            )
        yield

    app = FastAPI(
        title="Geo Tagging Vision",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    async def _image_or_error(request: Request) -> DecodedImage | JSONResponse:
        try:
            data = await _read_image(request, settings.max_image_bytes)
        except _TooLarge:
            return _error(413, "too_large", "Image is too large")
        if not data:
            return _error(422, "invalid_image", "Empty body")
        try:
            return decode(data)
        except InvalidImageError as exc:
            return _error(422, "invalid_image", str(exc))

    async def _ocr(image: DecodedImage) -> list[label.TextBox]:
        return await anyio.to_thread.run_sync(
            ocr.read_text, _ocr_input(image), settings.ocr_threads, limiter=ocr_slots
        )

    @app.middleware("http")
    async def internal_auth(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started = time.perf_counter()
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _VALID_REQUEST_ID.match(incoming) else uuid.uuid4().hex
        if request.url.path not in _PUBLIC_PATHS:
            supplied = request.headers.get("x-internal-token", "").encode()
            if not hmac.compare_digest(supplied, expected_token):
                logger.warning(
                    "rejected request without valid internal token",
                    extra={"fields": {"path": request.url.path, "request_id": request_id}},
                )
                return JSONResponse({"error": {"code": "forbidden", "message": "Forbidden"}}, 403)
        response = await call_next(request)
        response.headers["x-request-id"] = request_id
        if request.url.path not in _PUBLIC_PATHS:
            logger.info(
                "request",
                extra={
                    "fields": {
                        "path": request.url.path,
                        "status": response.status_code,
                        "request_id": request_id,
                        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                    }
                },
            )
        return response

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/v1/quality", response_model=QualityOut)
    async def image_quality(request: Request) -> QualityOut | JSONResponse:
        """Blur, brightness, perceptual hash, SHA-256 and EXIF time of one image."""
        try:
            data = await _read_image(request, settings.max_image_bytes)
        except _TooLarge:
            return _error(413, "too_large", "Image is too large")
        if not data:
            return _error(422, "invalid_image", "Empty body")
        try:
            image = decode(data)
        except InvalidImageError as exc:
            return _error(422, "invalid_image", str(exc))
        return QualityOut(
            sha256=quality.sha256_hex(data),
            size_bytes=len(data),
            format=image.format,
            width=image.width,
            height=image.height,
            blur_score=round(quality.blur_score(image), 2),
            brightness=round(quality.brightness(image), 1),
            phash=f"{quality.phash(image):016x}",
            exif_taken_at=quality.exif_taken_at(image),
        )

    @app.post("/v1/decode", response_model=DecodeOut)
    async def decode_barcode(request: Request) -> DecodeOut | JSONResponse:
        """Serial number from the label's DataMatrix (multi-scale retry)."""
        image = await _image_or_error(request)
        if isinstance(image, JSONResponse):
            return image
        found = await anyio.to_thread.run_sync(barcode.decode, image.pil.convert("L"))
        return DecodeOut(serial=found.text if found else None,
                         strategy=found.strategy if found else None)  # fmt: skip

    @app.post("/v1/ocr", response_model=OcrOut)
    async def read_label_text(
        request: Request, allowed_ref: Annotated[list[str] | None, Query()] = None
    ) -> OcrOut | JSONResponse:
        """OCR + field extraction: REF (checked against ``allowed_ref``), serial, mfg date."""
        image = await _image_or_error(request)
        if isinstance(image, JSONResponse):
            return image
        boxes = await _ocr(image)
        fields = label.extract(boxes, allowed_ref or [])
        return OcrOut(
            ref=RefOut(**_field(fields.ref).model_dump(), allowed=fields.ref_allowed),
            serial=_field(fields.serial),
            mfg_date=_field(fields.mfg_date),
            boxes=[OcrBox(text=b.text, score=round(b.score, 3), box=list(b.box)) for b in boxes],
        )

    @app.post("/v1/label", response_model=LabelOut)
    async def read_label(
        request: Request, allowed_ref: Annotated[list[str] | None, Query()] = None
    ) -> LabelOut | JSONResponse:
        """Everything the registration form pre-fills: serial (barcode, cross-checked by OCR),
        REF and manufacturing date (OCR)."""
        image = await _image_or_error(request)
        if isinstance(image, JSONResponse):
            return image
        t0 = time.perf_counter()
        boxes = await _ocr(image)
        t1 = time.perf_counter()
        fields = label.extract(boxes, allowed_ref or [])
        anchor = fields.sn_anchor
        sn_box = (anchor.left, anchor.top, anchor.right, anchor.bottom) if anchor else None
        found = await anyio.to_thread.run_sync(barcode.decode, image.pil.convert("L"), sn_box)
        t2 = time.perf_counter()
        serial = reconcile_serial(found.text if found else None, fields.serial)
        logger.info(
            "label read",
            extra={"fields": {
                "serial_source": serial.source, "serial_match": serial.match,
                "ref_allowed": fields.ref_allowed, "has_date": fields.mfg_date.value is not None,
                "barcode_strategy": found.strategy if found else None,
                "ocr_ms": round((t1 - t0) * 1000), "barcode_ms": round((t2 - t1) * 1000),
            }},
        )  # fmt: skip
        return LabelOut(
            serial=serial,
            ref=RefOut(**_field(fields.ref).model_dump(), allowed=fields.ref_allowed),
            mfg_date=_field(fields.mfg_date),
            barcode_strategy=found.strategy if found else None,
            boxes=[OcrBox(text=b.text, score=round(b.score, 3), box=list(b.box)) for b in boxes],
            timings_ms={"ocr": round((t1 - t0) * 1000, 1), "barcode": round((t2 - t1) * 1000, 1)},
        )

    @app.get("/v1/ping")
    async def ping() -> dict[str, str]:
        """Authenticated connectivity check used by the API's readiness probe."""
        return {"status": "ok"}

    return app
