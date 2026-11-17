"""Image quality (E5-4), measured on the four real console label photos in tests/fixtures."""

import hashlib
import io
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta, timezone
from itertools import combinations
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image, ImageFilter

from app import quality
from app.imaging import decode
from app.main import Settings, create_app

SECRET = "test-secret-0123456789abcdef0123456789"
AUTH = {"X-Internal-Token": SECRET, "Content-Type": "image/jpeg"}
LABELS = sorted((Path(__file__).parent / "fixtures" / "labels").glob("label-*.jpg"))
LABEL_BYTES = {p: p.read_bytes() for p in LABELS}  # read once, outside the async tests
BLUR_THRESHOLD = 60  # app_settings image_quality.min_blur_score
DUPLICATE_DISTANCE = 6  # app_settings image_quality.duplicate_phash_distance


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app(Settings(shared_secret=SECRET, log_level="WARNING", max_image_bytes=2_000_000))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://vision") as c:
        yield c


def _jpeg(img: Image.Image, quality_: int = 85, **kwargs: object) -> bytes:
    out = io.BytesIO()
    img.save(out, "JPEG", quality=quality_, **kwargs)
    return out.getvalue()


def _label(index: int = 0) -> Image.Image:
    return Image.open(LABELS[index]).convert("RGB")


def test_fixture_set_is_present() -> None:
    assert len(LABELS) == 4


@pytest.mark.parametrize("path", LABELS, ids=lambda p: p.stem)
async def test_real_label_photos_measure_as_sharp(client: AsyncClient, path: Path) -> None:
    data = LABEL_BYTES[path]
    resp = await client.post("/v1/quality", content=data, headers=AUTH)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["sha256"] == hashlib.sha256(data).hexdigest()
    assert (body["format"], body["width"], body["height"]) == ("JPEG", 1204, 1600)
    assert body["size_bytes"] == len(data)
    assert body["blur_score"] > 4 * BLUR_THRESHOLD  # measured 242-296 on these photos
    assert 60 < body["brightness"] < 200
    assert len(body["phash"]) == 16
    assert body["exif_taken_at"] is None  # messaging apps (and canvas captures) strip EXIF


@pytest.mark.parametrize("radius", [1.5, 4])
def test_blurred_photos_fall_below_the_threshold(radius: float) -> None:
    blurred = decode(_jpeg(_label().filter(ImageFilter.GaussianBlur(radius))))
    assert quality.blur_score(blurred) < BLUR_THRESHOLD


def test_same_photo_resaved_is_a_duplicate_but_other_consoles_are_not() -> None:
    original = _label()
    base = quality.phash(decode(_jpeg(original)))
    variants = [
        _jpeg(original, 50),  # recompressed
        _jpeg(original.resize((602, 800))),  # downscaled
        _jpeg(original.crop((30, 30, 1174, 1570)).resize((1204, 1600))),  # slight crop
    ]
    for data in variants:
        assert quality.hamming(base, quality.phash(decode(data))) <= DUPLICATE_DISTANCE

    hashes = [quality.phash(decode(p.read_bytes())) for p in LABELS]
    distances = [quality.hamming(a, b) for a, b in combinations(hashes, 2)]
    # Same label template on every console, yet photos of different consoles stay far apart
    # (measured minimum 16 bits), so the duplicate rule won't flag genuine visits.
    assert min(distances) > 2 * DUPLICATE_DISTANCE


def test_hash_helpers() -> None:
    assert quality.hamming(0b1011, 0b0001) == 2
    for value in (0, 1, (1 << 63) - 1, 1 << 63, (1 << 64) - 1):
        signed = quality.to_signed64(value)
        assert -(1 << 63) <= signed < (1 << 63)
        assert signed % (1 << 64) == value


def _exif_jpeg(tags: dict[int, str], sub: dict[int, str] | None = None) -> bytes:
    img = Image.new("RGB", (64, 48), "white")
    exif = img.getexif()
    for tag, value in tags.items():
        exif[tag] = value
    if sub:
        ifd = exif.get_ifd(0x8769)
        ifd.update(sub)
    return _jpeg(img, exif=exif)


def test_exif_capture_time_with_and_without_timezone() -> None:
    with_offset = decode(_exif_jpeg({}, {0x9003: "2026:11:05 10:30:00", 0x9011: "+05:30"}))
    assert quality.exif_taken_at(with_offset) == datetime(
        2026, 11, 5, 10, 30, tzinfo=timezone(timedelta(hours=5, minutes=30))
    )
    assert quality.exif_taken_at(with_offset).astimezone(UTC).hour == 5  # type: ignore[union-attr]

    negative = decode(_exif_jpeg({}, {0x9003: "2026:11:05 10:30:00", 0x9011: "-03:00"}))
    assert quality.exif_taken_at(negative).utcoffset() == timedelta(hours=-3)  # type: ignore[union-attr]

    naive = decode(_exif_jpeg({0x0132: "2026:01:02 03:04:05"}))  # IFD0 DateTime fallback
    assert quality.exif_taken_at(naive) == datetime(2026, 1, 2, 3, 4, 5)

    assert quality.exif_taken_at(decode(_exif_jpeg({0x0132: "not a date"}))) is None
    bad_offset = decode(_exif_jpeg({}, {0x9003: "2026:11:05 10:30:00", 0x9011: "+xx:yy"}))
    assert quality.exif_taken_at(bad_offset) == datetime(2026, 11, 5, 10, 30)


def test_exif_orientation_is_applied() -> None:
    img = Image.new("RGB", (200, 100), "white")
    exif = img.getexif()
    exif[0x0112] = 6  # rotate 90° CW on display
    decoded = decode(_jpeg(img, exif=exif))
    assert (decoded.width, decoded.height) == (100, 200)


@pytest.mark.parametrize("fmt", ["PNG", "WEBP"])
async def test_png_and_webp_are_accepted(client: AsyncClient, fmt: str) -> None:
    out = io.BytesIO()
    _label().resize((301, 400)).save(out, fmt)
    resp = await client.post("/v1/quality", content=out.getvalue(), headers=AUTH)
    assert resp.status_code == 200 and resp.json()["format"] == fmt


def _gif() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (10, 10)).save(out, "GIF")
    return out.getvalue()


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"not an image at all",
        b"<html><script>alert(1)</script></html>",
        LABEL_BYTES[LABELS[0]][:5000],  # truncated JPEG
    ],
    ids=["empty", "text", "html", "truncated"],
)
async def test_invalid_images_are_refused(client: AsyncClient, data: bytes) -> None:
    resp = await client.post("/v1/quality", content=data, headers=AUTH)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "invalid_image"


async def test_unsupported_formats_and_bombs_are_refused(client: AsyncClient) -> None:
    assert (await client.post("/v1/quality", content=_gif(), headers=AUTH)).status_code == 422
    bomb = io.BytesIO()
    Image.new("L", (10_000, 10_000)).save(bomb, "PNG")  # 100 MP, a few KB compressed
    resp = await client.post("/v1/quality", content=bomb.getvalue(), headers=AUTH)
    assert resp.status_code == 422


async def test_oversized_uploads_are_refused(client: AsyncClient) -> None:
    big = b"\xff\xd8" + b"0" * 2_100_000
    declared = await client.post("/v1/quality", content=big, headers=AUTH)
    assert declared.status_code == 413

    async def chunks() -> AsyncIterator[bytes]:  # no Content-Length: enforced while streaming
        for _ in range(30):
            yield b"0" * 100_000

    streamed = await client.post("/v1/quality", content=chunks(), headers=AUTH)
    assert streamed.status_code == 413


async def test_quality_requires_the_internal_token(client: AsyncClient) -> None:
    resp = await client.post("/v1/quality", content=LABEL_BYTES[LABELS[0]])
    assert resp.status_code == 403
