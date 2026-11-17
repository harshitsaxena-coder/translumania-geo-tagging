"""Field extraction from OCR results of an IVL console rating label (tasks E5-2, E5-3).

The label layout (verified on real consoles)::

    REF  825Dx                   <- REF box, model number to its right on the same line
    SN   ┌──────────────┐
         │ 53941        │ ▦▦     <- serial (also in the DataMatrix), right of the SN symbol
    🏭   │ 2024-08-01   │ ▦▦     <- manufacturing date, under the serial
         └──────────────┘

Extraction is anchored to the "REF" and "SN" boxes instead of searching the whole label, because
the label also carries other numbers (postcodes "95054", "D18 X5R3", certification "2797",
"LBL 64325 REV A"...). Pure functions: easy to test on recorded OCR output.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

Point = tuple[float, float]

_DATE = re.compile(r"(?<!\d)(20\d{2})\s*[-./]\s*(\d{1,2})\s*[-./]\s*(\d{1,2})(?!\d)")
_SERIAL = re.compile(r"^[A-Z0-9-]{3,32}$")
# Characters OCR commonly confuses with digits; applied only where the allowed value has a digit.
_TO_DIGIT = str.maketrans({"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5",
                           "B": "8", "G": "6"})  # fmt: skip


@dataclass(frozen=True, slots=True)
class TextBox:
    text: str
    score: float
    box: tuple[Point, Point, Point, Point]  # clockwise from top-left

    @property
    def left(self) -> float:
        return min(p[0] for p in self.box)

    @property
    def right(self) -> float:
        return max(p[0] for p in self.box)

    @property
    def top(self) -> float:
        return min(p[1] for p in self.box)

    @property
    def bottom(self) -> float:
        return max(p[1] for p in self.box)

    @property
    def height(self) -> float:
        return max(1.0, self.bottom - self.top)

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def clean(self) -> str:
        return " ".join(self.text.split()).strip()


@dataclass(frozen=True, slots=True)
class Field:
    value: str | None  # normalised value (None when not found or not acceptable)
    raw: str | None  # what OCR read
    confidence: float  # OCR score of the box (0 when not found)


@dataclass(frozen=True, slots=True)
class LabelFields:
    ref: Field
    ref_allowed: bool
    serial: Field
    mfg_date: Field
    sn_anchor: TextBox | None  # where the SN symbol is (used to crop for barcode retries)


def _same_line(anchor: TextBox, other: TextBox) -> bool:
    return abs(other.cy - anchor.cy) <= 0.75 * max(anchor.height, other.height)


def _token_is(box: TextBox, word: str) -> bool:
    return box.clean.upper().strip(":.") == word


# ---------------------------------------------------------------- REF


def normalise_ref(raw: str, allowed: list[str]) -> str | None:
    """Map an OCR reading to the canonical allowed model number, tolerating OCR confusions."""
    candidate = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    if not candidate:
        return None
    for value in allowed:
        target = value.upper()
        if candidate == target:
            return value
        if len(candidate) == len(target):
            fixed = "".join(
                c.translate(_TO_DIGIT) if t.isdigit() else c
                for c, t in zip(candidate, target, strict=True)
            )
            if fixed == target:
                return value
    return None


def extract_ref(boxes: list[TextBox], allowed: list[str]) -> tuple[Field, bool]:
    for anchor in boxes:
        text = anchor.clean
        upper = text.upper()
        if upper.startswith("REF") and len(text) > 3 and not upper[3].isalpha():
            raw = text[3:].strip(" :.")  # "REF 825D" read as one box
            value = normalise_ref(raw, allowed)
            return Field(value, raw, anchor.score), value is not None
        if not _token_is(anchor, "REF"):
            continue
        right = sorted(
            (b for b in boxes if b is not anchor and b.left >= anchor.right - 2 and _same_line(anchor, b)),
            key=lambda b: b.left - anchor.right,
        )  # fmt: skip
        if right:
            raw = right[0].clean
            value = normalise_ref(raw, allowed)
            return Field(value, raw, min(anchor.score, right[0].score)), value is not None
    return Field(None, None, 0.0), False


# ---------------------------------------------------------------- date


def parse_date(text: str, today: date | None = None) -> str | None:
    """YYYY-MM-DD (also . or / separators, stray spaces) → ISO date, if it is a real past date."""
    match = _DATE.search(text)
    if not match:
        return None
    year, month, day = (int(g) for g in match.groups())
    try:
        parsed = date(year, month, day)
    except ValueError:
        return None
    if not date(2010, 1, 1) <= parsed <= (today or date.today()):
        return None  # consoles weren't made before 2010 or in the future
    return parsed.isoformat()


# ---------------------------------------------------------------- SN box (serial + date)


def _sn_anchor(boxes: list[TextBox]) -> TextBox | None:
    return next((b for b in boxes if _token_is(b, "SN")), None)


def _near_sn(anchor: TextBox, box: TextBox) -> bool:
    """Right of the SN symbol, from just above it down to ~3 lines below (the SN/date box)."""
    return (
        box.left >= anchor.right - 2
        and anchor.top - 1.5 * anchor.height <= box.cy <= anchor.bottom + 3.5 * anchor.height
    )


def extract_sn_box(
    boxes: list[TextBox], today: date | None = None
) -> tuple[Field, Field, TextBox | None]:
    anchor = _sn_anchor(boxes)
    candidates = [b for b in boxes if anchor is None or _near_sn(anchor, b)]

    date_box: TextBox | None = None
    date_value: str | None = None
    for box in sorted(candidates, key=lambda b: (b.top, b.left)):
        parsed = parse_date(box.clean, today)
        if parsed:
            date_box, date_value = box, parsed
            break

    def serial_like(box: TextBox) -> str | None:
        token = re.sub(r"\s", "", box.clean).upper()
        if box is date_box or not _SERIAL.match(token) or sum(c.isdigit() for c in token) < 3:
            return None
        return token

    serial_box: TextBox | None = None
    serial_value: str | None = None
    if anchor is not None:
        options = [(b, s) for b in candidates if (s := serial_like(b))]
        # Closest to the SN symbol (serial sits on/just below its line, before the date).
        options.sort(key=lambda bs: abs(bs[0].cy - anchor.cy) + 0.1 * (bs[0].left - anchor.right))
        if options:
            serial_box, serial_value = options[0]
    elif date_box is not None:
        # No SN symbol read: take the serial-shaped box directly above the date.
        above = [
            (b, s)
            for b in boxes
            if (s := serial_like(b)) and b.bottom <= date_box.top + 0.5 * date_box.height
            and abs(b.left - date_box.left) <= 3 * date_box.height
            and date_box.top - b.bottom <= 2.5 * date_box.height
        ]  # fmt: skip
        if above:
            serial_box, serial_value = max(above, key=lambda bs: bs[0].bottom)

    serial = Field(serial_value, serial_box.clean if serial_box else None,
                   serial_box.score if serial_box else 0.0)  # fmt: skip
    mfg = Field(date_value, date_box.clean if date_box else None,
                date_box.score if date_box else 0.0)  # fmt: skip
    return serial, mfg, anchor


def extract(
    boxes: list[TextBox], allowed_refs: list[str], today: date | None = None
) -> LabelFields:
    ref, allowed = extract_ref(boxes, allowed_refs)
    serial, mfg, anchor = extract_sn_box(boxes, today)
    return LabelFields(ref=ref, ref_allowed=allowed, serial=serial, mfg_date=mfg, sn_anchor=anchor)
