"""Real-label fixture suite (E5-5): barcode + OCR on the four real console label photos.

Reports accuracy (printed in the test output and asserted). The rule that matters most is
precision: a field may be left empty for the user to type, but it must never be filled with a
wrong value. Degraded variants (smaller, recompressed, slightly rotated/blurred) check that this
holds beyond the clean photos.
"""

import io
import socket
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image, ImageFilter

from app import ocr
from app.main import Settings, create_app

SECRET = "test-secret-0123456789abcdef0123456789"
HEADERS = {"X-Internal-Token": SECRET, "Content-Type": "image/jpeg"}
FIXTURES = Path(__file__).parent / "fixtures" / "labels"
EXPECTED = {
    "46893": {"ref": "825D", "date": "2022-08-22"},
    "47074": {"ref": "825D", "date": "2022-09-21"},
    "47878": {"ref": "825D", "date": "2023-06-02"},
    "53941": {"ref": "825Dx", "date": "2024-08-01"},
}
PHOTOS = {sn: (FIXTURES / f"label-{sn}.jpg").read_bytes() for sn in EXPECTED}
QUERY = "?allowed_ref=825D&allowed_ref=825Dx"


@pytest.fixture(scope="module")
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app(Settings(shared_secret=SECRET, log_level="WARNING", warmup=False))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://vision") as c:
        yield c


def _jpeg(img: Image.Image, quality: int = 85) -> bytes:
    out = io.BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=quality)
    return out.getvalue()


async def _label(client: AsyncClient, data: bytes) -> dict[str, Any]:
    resp = await client.post(f"/v1/label{QUERY}", content=data, headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body: dict[str, Any] = resp.json()
    return body


@pytest.mark.parametrize("serial", EXPECTED)
async def test_clean_photos_read_every_field_correctly(client: AsyncClient, serial: str) -> None:
    body = await _label(client, PHOTOS[serial])
    assert body["serial"] == {
        "value": serial,
        "source": "barcode",
        "barcode": serial,
        "ocr": serial,
        "match": True,  # OCR independently confirms the barcode
        "confidence": 1.0,
    }
    assert body["ref"]["value"] == EXPECTED[serial]["ref"] and body["ref"]["allowed"] is True
    assert body["mfg_date"]["value"] == EXPECTED[serial]["date"]
    assert body["mfg_date"]["confidence"] > 0.9
    assert body["timings_ms"]["ocr"] > 0 and body["boxes"]


def _variants(photo: bytes) -> dict[str, bytes]:
    img = Image.open(io.BytesIO(photo))
    return {
        "downscaled 60%": _jpeg(img.resize((round(img.width * 0.6), round(img.height * 0.6)))),
        "jpeg q40": _jpeg(img, 40),
        "rotated 4°": _jpeg(img.rotate(4, resample=Image.Resampling.BICUBIC, fillcolor="white")),
        "slight blur": _jpeg(img.filter(ImageFilter.GaussianBlur(1))),
    }


async def test_degraded_photos_never_produce_wrong_values(client: AsyncClient) -> None:
    filled = correct = 0
    report: list[str] = []
    for serial, photo in PHOTOS.items():
        for name, data in _variants(photo).items():
            body = await _label(client, data)
            got = {
                "serial": body["serial"]["value"],
                "ref": body["ref"]["value"],
                "date": body["mfg_date"]["value"],
            }
            want = {"serial": serial, **EXPECTED[serial]}
            for key, value in got.items():
                if value is not None:
                    filled += 1
                    correct += value == want[key]
                    assert value == want[key], f"{serial} {name}: {key} read as {value!r}"
            report.append(f"{serial} {name:15s} {got}")
    total = len(PHOTOS) * 4 * 3
    print(f"\nlabel fixtures, degraded: {filled}/{total} fields filled, {correct}/{filled} correct")
    print("\n".join(report))
    assert filled / total >= 0.75  # most fields are still read on poorer photos


async def test_decode_endpoint_reads_all_four_with_multiscale_retry(client: AsyncClient) -> None:
    strategies = {}
    for serial, photo in PHOTOS.items():
        resp = await client.post("/v1/decode", content=photo, headers=HEADERS)
        assert resp.json()["serial"] == serial
        strategies[serial] = resp.json()["strategy"]
    assert strategies["46893"] != "full"  # the tilted label needs the retry


async def test_ocr_endpoint_returns_fields_and_boxes(client: AsyncClient) -> None:
    resp = await client.post(f"/v1/ocr{QUERY}", content=PHOTOS["53941"], headers=HEADERS)
    body = resp.json()
    assert body["ref"]["value"] == "825Dx" and body["serial"]["value"] == "53941"
    assert body["mfg_date"]["value"] == "2024-08-01"
    assert any(b["text"] == "REF" for b in body["boxes"])
    without_list = await client.post("/v1/ocr", content=PHOTOS["53941"], headers=HEADERS)
    assert without_list.json()["ref"] == {  # nothing allowed → raw kept, value withheld
        "value": None, "raw": "825Dx", "confidence": without_list.json()["ref"]["confidence"],
        "allowed": False,
    }  # fmt: skip


async def test_label_without_a_barcode_falls_back_to_ocr(client: AsyncClient) -> None:
    img = Image.open(io.BytesIO(PHOTOS["47878"])).convert("RGB")
    img.paste((200, 200, 200), (700, 960, 820, 1060))  # cover the DataMatrix
    body = await _label(client, _jpeg(img))
    assert body["serial"]["value"] == "47878" and body["serial"]["source"] == "ocr"
    assert body["barcode_strategy"] is None


async def test_blank_image_reads_nothing(client: AsyncClient) -> None:
    body = await _label(client, _jpeg(Image.new("RGB", (800, 1000), "white")))
    assert body["serial"]["value"] is None
    assert body["ref"]["value"] is None and body["mfg_date"]["value"] is None


@pytest.mark.parametrize("path", ["/v1/decode", "/v1/ocr", "/v1/label"])
async def test_endpoints_require_token_and_valid_images(client: AsyncClient, path: str) -> None:
    assert (await client.post(path, content=PHOTOS["53941"])).status_code == 403
    bad = await client.post(path, content=b"not an image", headers=HEADERS)
    assert bad.status_code == 422
    empty = await client.post(path, content=b"", headers=HEADERS)
    assert empty.status_code == 422


def test_ocr_models_load_without_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """The service runs on a private network: the OCR engine must never download models."""

    def no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    assert ocr.engine(threads=3) is not None  # a fresh engine (other tests use 2 threads)
    assert ocr.warm_up(3) >= 1  # and it reads text with no network at all


async def test_warmup_runs_at_startup() -> None:
    app = create_app(Settings(shared_secret=SECRET, log_level="WARNING", warmup=True))
    async with app.router.lifespan_context(app):
        pass  # completes without error after running OCR once
