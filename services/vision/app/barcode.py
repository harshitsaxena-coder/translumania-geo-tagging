"""DataMatrix decoding with zxing-cpp and multi-scale retry (task E5-1).

The console labels' DataMatrix holds the serial number as plain text. A single pass over the
whole photo reads 3 of the 4 real labels; the tilted one decodes after rescaling (0.5x-2x) or
when cropped to the SN box, so we retry at several scales and, when OCR has located the "SN"
symbol, on a crop of that area.
"""

from __future__ import annotations

from dataclasses import dataclass

import zxingcpp
from PIL import Image

_SCALES = (1.0, 0.75, 0.5, 1.5, 2.0)
_MAX_PIXELS = 16_000_000  # don't upscale beyond this


@dataclass(frozen=True, slots=True)
class BarcodeResult:
    text: str
    strategy: str  # which attempt succeeded, e.g. "scale 0.75" or "crop sn x2"


def _read(img: Image.Image) -> str | None:
    for result in zxingcpp.read_barcodes(
        img, formats=zxingcpp.BarcodeFormats(zxingcpp.BarcodeFormat.DataMatrix)
    ):
        text = result.text.strip()
        if result.valid and text:
            return text
    return None


def _scaled(img: Image.Image, scale: float) -> Image.Image:
    if scale == 1.0:
        return img
    size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
    return img.resize(size, Image.Resampling.LANCZOS)


def decode(
    gray: Image.Image, sn_box: tuple[float, float, float, float] | None = None
) -> BarcodeResult | None:
    """``gray``: 8-bit grayscale label photo. ``sn_box``: (left, top, right, bottom) of the SN
    symbol, if known; the DataMatrix is to its right on the same rows."""
    for scale in _SCALES:
        if gray.width * gray.height * scale * scale > _MAX_PIXELS:
            continue
        text = _read(_scaled(gray, scale))
        if text:
            return BarcodeResult(text, "full" if scale == 1.0 else f"scale {scale:g}")
    if sn_box is not None:
        _, top, right, bottom = sn_box
        h = max(1.0, bottom - top)
        crop = gray.crop((
            int(max(0, right)),
            int(max(0, top - 2 * h)),
            int(min(gray.width, right + 14 * h)),
            int(min(gray.height, bottom + 4 * h)),
        ))  # fmt: skip
        for scale in (1.0, 2.0):
            text = _read(_scaled(crop, scale))
            if text:
                return BarcodeResult(text, f"crop sn x{scale:g}")
    return None
