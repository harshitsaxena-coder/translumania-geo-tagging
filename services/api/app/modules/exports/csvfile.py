"""Writing CSV that is safe to open in Excel / Google Sheets.

Spreadsheets run a cell that starts with ``=``, ``+``, ``-``, ``@`` (or a tab / carriage return
before one) as a formula, so a hospital name typed by field staff could otherwise execute on the
reader's computer ("CSV injection"). Such text cells are prefixed with an apostrophe, which the
spreadsheet shows as plain text. Numbers are written as numbers, so negative values stay numeric.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta, timezone

# India has a single time zone without daylight saving; a fixed offset needs no tz database.
IST = timezone(timedelta(hours=5, minutes=30), "IST")

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")

Cell = str | int | float | bool | datetime | None


def cell(value: Cell) -> str | int | float:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, int | float):
        return round(value, 6) if isinstance(value, float) else value
    if isinstance(value, datetime):
        return value.astimezone(IST).strftime("%Y-%m-%d %H:%M")
    text = str(value)
    return "'" + text if text.startswith(_FORMULA_START) else text


def encode(rows: Iterable[Sequence[Cell]]) -> str:
    """CSV text (CRLF line endings, as spreadsheets expect) for these rows."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerows([cell(v) for v in row] for row in rows)
    return buffer.getvalue()


# Excel needs a byte-order mark to read UTF-8 (hospital names in Marathi/Hindi, "°", "—").
BOM = "﻿"
