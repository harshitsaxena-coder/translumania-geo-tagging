"""Safe image decoding shared by all vision endpoints.

Untrusted bytes: the format is checked by magic number (never by file name or declared type),
the pixel count is capped before decoding (decompression bombs), and EXIF orientation is applied
so width/height match what the user saw.
"""

from __future__ import annotations

import io
import warnings
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from PIL import Image, ImageOps

MAX_PIXELS = 40_000_000  # ~40 MP: far above any phone photo we accept, far below a bomb
_FORMATS = {"JPEG", "PNG", "WEBP"}


class InvalidImageError(ValueError):
    """Bytes are not a supported, decodable image."""


@dataclass(frozen=True, slots=True)
class DecodedImage:
    pil: Image.Image  # RGB, orientation applied
    format: str  # JPEG / PNG / WEBP
    exif: Image.Exif

    @property
    def width(self) -> int:
        return self.pil.width

    @property
    def height(self) -> int:
        return self.pil.height

    def gray(self, max_side: int | None = None) -> npt.NDArray[np.uint8]:
        """8-bit grayscale array, optionally downscaled so the longer side is ``max_side``."""
        img = self.pil
        if max_side and max(img.size) > max_side:
            scale = max_side / max(img.size)
            img = img.resize(
                (max(1, round(img.width * scale)), max(1, round(img.height * scale))),
                Image.Resampling.LANCZOS,
            )
        return np.asarray(img.convert("L"), dtype=np.uint8)


def decode(data: bytes) -> DecodedImage:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            probe = Image.open(io.BytesIO(data))
            if probe.format not in _FORMATS:
                raise InvalidImageError(f"Unsupported image format: {probe.format}")
            if probe.width * probe.height > MAX_PIXELS:
                raise InvalidImageError("Image has too many pixels")
            exif = probe.getexif()
            probe.load()  # full decode: catches truncated/corrupt files
            oriented = ImageOps.exif_transpose(probe)
            fmt = probe.format
    except InvalidImageError:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombWarning,
            Image.DecompressionBombError) as exc:  # fmt: skip
        raise InvalidImageError("Not a valid image") from exc
    return DecodedImage(oriented.convert("RGB"), fmt, exif)
