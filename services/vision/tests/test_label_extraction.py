"""Field extraction rules (E5-2) and serial reconciliation (E5-3) on recorded/synthetic OCR boxes."""

from datetime import date

import pytest

from app.label import Field, TextBox, extract, normalise_ref, parse_date
from app.main import reconcile_serial

ALLOWED = ["825D", "825Dx"]
TODAY = date(2026, 11, 6)


def box(
    text: str, x: float, y: float, w: float = 60, h: float = 24, score: float = 0.99
) -> TextBox:
    return TextBox(text, score, ((x, y), (x + w, y), (x + w, y + h), (x, y + h)))


def label_53941() -> list[TextBox]:
    """Recorded OCR layout of the real label 53941 (positions rounded), incl. the distractors."""
    return [
        box("5403 Betsy Ross Drive", 544, 627, 240),
        box("Santa Clara, CA 95054", 545, 654, 240),
        box("Dublin 18", 545, 815, 100),
        box("D18 X5R3", 544, 839, 100),
        box("REF", 444, 913, 50),
        box("825Dx", 550, 911, 80),
        box("SN", 452, 974, 40),
        box("53941", 588, 984, 80),
        box("2024-08-01", 544, 1023, 150),
        box("360004", 524, 1367, 70, 14),
        box("2797", 808, 1421, 50),
        box("LBL 64325 REV A", 732, 1448, 120, 14),
    ]


def test_real_layout_extracts_every_field_and_ignores_distractors() -> None:
    fields = extract(label_53941(), ALLOWED, TODAY)
    assert (fields.ref.value, fields.ref_allowed) == ("825Dx", True)
    assert fields.serial.value == "53941"  # not 95054, 18, 2797 or 360004
    assert fields.mfg_date.value == "2024-08-01"
    assert fields.sn_anchor is not None and fields.sn_anchor.text == "SN"


def test_ref_read_as_one_box_and_with_ocr_confusions() -> None:
    merged = [box("REF 825D", 400, 900, 140)]
    assert extract(merged, ALLOWED, TODAY).ref.value == "825D"
    assert normalise_ref("B25D", ALLOWED) == "825D"  # B misread for 8
    assert normalise_ref("825DX", ALLOWED) == "825Dx"  # case
    assert normalise_ref("8 2 5 D x", ALLOWED) == "825Dx"  # spacing
    assert normalise_ref("825O", ALLOWED) is None  # letter position stays a letter
    assert normalise_ref("", ALLOWED) is None


def test_unknown_model_is_reported_not_guessed() -> None:
    boxes = [box("REF", 400, 900, 50), box("830X", 500, 902, 80)]
    fields = extract(boxes, ALLOWED, TODAY)
    assert fields.ref == Field(None, "830X", 0.99)  # raw kept for the admin, value withheld
    assert fields.ref_allowed is False


def test_ref_value_must_be_on_the_same_line() -> None:
    boxes = [box("REF", 400, 900, 50), box("825D", 500, 960, 80)]  # one line lower
    assert extract(boxes, ALLOWED, TODAY).ref.value is None
    assert extract([box("LBL 64325 REV A", 700, 1440, 120)], ALLOWED, TODAY).ref.raw is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2024-08-01", "2024-08-01"),
        ("2024.08.01", "2024-08-01"),
        ("2024/8/1", "2024-08-01"),
        ("2024 - 08 - 01", "2024-08-01"),
        ("MFG 2023-06-02", "2023-06-02"),
        ("2024-13-01", None),  # no 13th month
        ("2023-02-30", None),  # no 30 February
        ("2027-01-01", None),  # future
        ("2005-01-01", None),  # before these consoles existed
        ("12024-08-01", None),
        ("53941", None),
    ],
)
def test_date_parsing(text: str, expected: str | None) -> None:
    assert parse_date(text, TODAY) == expected


def test_serial_falls_back_to_the_box_above_the_date_without_an_sn_symbol() -> None:
    boxes = [b for b in label_53941() if b.text != "SN"]
    fields = extract(boxes, ALLOWED, TODAY)
    assert fields.serial.value == "53941"
    assert fields.mfg_date.value == "2024-08-01"
    assert fields.sn_anchor is None


def test_nothing_found_returns_empty_fields() -> None:
    fields = extract([box("Shockwave Medical", 100, 100, 200)], ALLOWED, TODAY)
    assert fields.ref.value is None and fields.serial.value is None
    assert fields.mfg_date.value is None and fields.ref.confidence == 0.0


def test_serial_reconciliation_prefers_the_barcode_and_flags_disagreement() -> None:
    ocr_ok = Field("53941", "53941", 0.98)
    agree = reconcile_serial("53941", ocr_ok)
    assert (agree.value, agree.source, agree.match, agree.confidence) == (
        "53941",
        "barcode",
        True,
        1.0,
    )

    disagree = reconcile_serial("53941", Field("53947", "53947", 0.7))
    assert (disagree.value, disagree.match) == ("53941", False)  # barcode wins, mismatch flagged

    ocr_only = reconcile_serial(None, ocr_ok)
    assert (ocr_only.value, ocr_only.source, ocr_only.match) == ("53941", "ocr", None)
    assert ocr_only.confidence == 0.98

    barcode_only = reconcile_serial("53941", Field(None, None, 0.0))
    assert (barcode_only.source, barcode_only.match) == ("barcode", None)

    none = reconcile_serial(None, Field(None, None, 0.0))
    assert none.value is None and none.source is None
