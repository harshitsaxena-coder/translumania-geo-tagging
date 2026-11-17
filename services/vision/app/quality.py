"""Image quality and identity metrics (task E5-4).

The vision service reports raw measurements; the API applies the business thresholds stored in
``app_settings`` (e.g. minimum blur score, duplicate distance), so rules can change without
redeploying this service.

* **blur_score**: variance of the Laplacian on a grayscale copy scaled to 1000 px on the long
  side (so the score doesn't depend on the phone's camera resolution). Higher = sharper.
* **phash**: 64-bit perceptual hash (DCT of a 32x32 grayscale thumbnail, low 8x8 frequencies vs
  their median). Near-identical photos differ in only a few bits (Hamming distance).
* **brightness**: mean luminance 0-255 (very dark/bright photos are flagged by the API).
* **sha256**: exact-duplicate fingerprint of the uploaded bytes.
* **exif_taken_at**: camera timestamp when present. Photos taken with the app's live camera are
  canvas captures and carry no EXIF, so freshness is judged from the app's capture time and the
  upload time instead; this field is informational.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

import cv2
import numpy as np
from PIL import ExifTags, Image

from app.imaging import DecodedImage

_BLUR_SIDE = 1000
_EXIF_IFD = 0x8769
_DATETIME_ORIGINAL = ExifTags.Base.DateTimeOriginal
_OFFSET_TIME_ORIGINAL = ExifTags.Base.OffsetTimeOriginal
_DATETIME = ExifTags.Base.DateTime


def blur_score(image: DecodedImage) -> float:
    gray = image.gray(_BLUR_SIDE)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def brightness(image: DecodedImage) -> float:
    return float(image.gray(_BLUR_SIDE).mean())


def phash(image: DecodedImage) -> int:
    """Unsigned 64-bit perceptual hash."""
    small = image.pil.convert("L").resize((32, 32), Image.Resampling.LANCZOS)
    dct = cv2.dct(np.asarray(small, dtype=np.float32))
    low = dct[:8, :8].flatten()
    median = np.median(low[1:])  # ignore the DC term (overall brightness)
    bits = 0
    for value in low:
        bits = (bits << 1) | int(value > median)
    return bits


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def to_signed64(value: int) -> int:
    """Store an unsigned 64-bit hash in a signed BIGINT column without losing bits."""
    return value - (1 << 64) if value >= (1 << 63) else value


def exif_taken_at(image: DecodedImage) -> datetime | None:
    exif = image.exif
    sub = exif.get_ifd(_EXIF_IFD)
    raw = sub.get(_DATETIME_ORIGINAL) or exif.get(_DATETIME)
    if not isinstance(raw, str):
        return None
    try:
        taken = datetime.strptime(raw.strip(), "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    offset = sub.get(_OFFSET_TIME_ORIGINAL)
    if isinstance(offset, str) and len(offset) == 6 and offset[0] in "+-":
        try:
            hours, minutes = int(offset[1:3]), int(offset[4:6])
        except ValueError:
            return taken
        delta = timedelta(hours=hours, minutes=minutes)
        return taken.replace(tzinfo=timezone(delta if offset[0] == "+" else -delta))
    return taken  # naive: camera local time, zone unknown


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
