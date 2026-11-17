"""Hospital master import (E12-12): check a CSV, then save the reviewed rows in one transaction.

Flow: the admin uploads the client's CSV → ``check`` parses it (Python's csv module: quotes,
commas in addresses, Excel's byte-order mark), validates every row and says what will happen
(new / update / unchanged / error) → the browser locates rows without coordinates through the
address lookup (E13-2) and the admin reviews them on a map → ``apply`` checks the rows again and
creates or updates them together, auditing each hospital.

Matching is on name + city (case-insensitive), as the database's unique index. An update only
fills the values the file gives (empty cells never erase data) and makes the hospital ACTIVE: the
client's master list is authoritative, so it also approves hospitals field staff added. Nothing
is ever deleted.
"""

from __future__ import annotations

import csv
import io
import re
import uuid
from collections import Counter
from typing import Any, Literal

from pydantic import Field, ValidationError, model_validator
from sqlalchemy import func, select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, ValidationFailedError
from app.core.logging import get_logger
from app.core.schemas import ApiModel
from app.models import Hospital, User
from app.models.enums import HospitalStatus
from app.modules.audit import service as audit
from app.modules.hospitals.schemas import Lat, Lng

logger = get_logger("hospitals.import")

MAX_ROWS = 2_000
MAX_CSV_CHARS = 1_000_000

# Accepted column names (lower-case, spaces/underscores ignored) → field.
_COLUMNS = {
    "name": "name", "hospital": "name", "hospitalname": "name",
    "city": "city", "town": "city",
    "state": "state",
    "pincode": "pincode", "pin": "pincode", "postcode": "pincode", "pinzip": "pincode",
    "address": "address",
    "region": "region", "zone": "region",
    "lat": "lat", "latitude": "lat",
    "lng": "lng", "lon": "lng", "long": "lng", "longitude": "lng",
}  # fmt: skip
# Name and city are the match key: an import never renames (e.g. "pune" vs "Pune").
_COMPARED = ("state", "pincode", "address", "region", "lat", "lng")


class ImportRow(ApiModel):
    line: int = Field(ge=1)  # line in the file (header = 1), for messages
    name: str = Field(min_length=2, max_length=200)
    city: str = Field(min_length=2, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    pincode: str | None = Field(default=None, pattern=r"^\d{6}$")
    address: str | None = Field(default=None, max_length=500)
    region: str | None = Field(default=None, max_length=60)
    lat: Lat | None = None
    lng: Lng | None = None

    @model_validator(mode="after")
    def _pair(self) -> ImportRow:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("latitude and longitude go together")
        return self


Action = Literal["new", "update", "unchanged", "error"]


class CheckedRow(ApiModel):
    line: int
    action: Action
    errors: list[str]
    row: ImportRow | None  # cleaned values (None when the row can't be read)
    raw: dict[str, str]  # the cells as in the file, to show next to errors
    hospital_id: uuid.UUID | None  # the existing hospital an update/unchanged row matches
    changes: list[str]  # fields an update fills or changes
    has_position: bool  # the matched hospital already has coordinates (no lookup needed)


class CheckRequest(ApiModel):
    csv: str = Field(min_length=1, max_length=MAX_CSV_CHARS)


class CheckResult(ApiModel):
    rows: list[CheckedRow]
    ignored_columns: list[str]
    counts: dict[str, int]


class ApplyRequest(ApiModel):
    rows: list[ImportRow] = Field(min_length=1, max_length=MAX_ROWS)


class ApplyResult(ApiModel):
    created: int
    updated: int
    unchanged: int


def _column(header: str) -> str | None:
    return _COLUMNS.get(re.sub(r"[\s_\-./]", "", header.strip().lower()))


def _message(error: ValidationError) -> list[str]:
    out = []
    for e in error.errors():
        field = ".".join(str(p) for p in e["loc"]) or "row"
        text = e["msg"].removeprefix("Value error, ")
        if e["type"] == "string_pattern_mismatch" and field == "pincode":
            text = "should be 6 digits"
        out.append(f"{field}: {text}" if field != "row" else text)
    return out


def parse(text: str) -> tuple[list[tuple[int, dict[str, str]]], list[str]]:
    """Rows as {field: cell} with their line numbers, and the columns that weren't recognised."""
    reader = csv.reader(io.StringIO(text.removeprefix("﻿")))
    try:
        header = next(reader)
    except StopIteration:
        raise ValidationFailedError("The file is empty", code="import_empty") from None
    fields = [_column(h) for h in header]
    if "name" not in fields or "city" not in fields:
        raise ValidationFailedError(
            "The file needs at least the columns 'name' and 'city'",
            code="import_columns_missing",
            details={"columns": header[:30]},
        )
    ignored = [h.strip() for h, f in zip(header, fields, strict=True) if f is None and h.strip()]
    rows: list[tuple[int, dict[str, str]]] = []
    for cells in reader:
        if not any(c.strip() for c in cells):
            continue  # blank line
        if len(rows) == MAX_ROWS:
            raise ValidationFailedError(
                f"At most {MAX_ROWS:,} hospitals per file; split it into smaller files",
                code="import_too_many_rows",
            )
        values = {
            f: cells[i].strip()
            for i, f in enumerate(fields)
            if f is not None and i < len(cells) and cells[i].strip()
        }
        rows.append((reader.line_num, values))
    return rows, ignored


def _to_row(line: int, values: dict[str, Any]) -> tuple[ImportRow | None, list[str]]:
    try:
        return ImportRow.model_validate({"line": line, **values}), []
    except ValidationError as error:
        return None, _message(error)


async def _existing(db: AsyncSession, rows: list[ImportRow]) -> dict[tuple[str, str], Hospital]:
    keys = {(r.name.lower(), r.city.lower()) for r in rows}
    if not keys:
        return {}
    found = await db.execute(
        select(Hospital).where(
            tuple_(func.lower(Hospital.name), func.lower(Hospital.city)).in_(list(keys))
        )
    )
    return {(h.name.lower(), h.city.lower()): h for h in found.scalars()}


def _changes(row: ImportRow, hospital: Hospital) -> list[str]:
    changes = [
        f for f in _COMPARED if (v := getattr(row, f)) is not None and v != getattr(hospital, f)
    ]
    if hospital.status != HospitalStatus.ACTIVE:
        changes.append("status")
    return changes


async def check(db: AsyncSession, text: str) -> CheckResult:
    parsed, ignored = parse(text)
    cleaned = [(line, raw, *_to_row(line, raw)) for line, raw in parsed]
    existing = await _existing(db, [r for _, _, r, _ in cleaned if r is not None])
    seen: dict[tuple[str, str], int] = {}
    out: list[CheckedRow] = []
    for line, raw, row, row_errors in cleaned:
        errors = list(row_errors)
        hospital: Hospital | None = None
        changes: list[str] = []
        if row is not None:
            key = (row.name.lower(), row.city.lower())
            if key in seen:
                errors = [f"same hospital as line {seen[key]}"]
            seen.setdefault(key, line)
            hospital = existing.get(key)
            changes = _changes(row, hospital) if hospital else []
        action: Action = (
            "error" if errors else "new" if hospital is None else "update" if changes
            else "unchanged"
        )  # fmt: skip
        out.append(
            CheckedRow(
                line=line, action=action, errors=errors, row=row,
                raw=raw, hospital_id=hospital.id if hospital else None, changes=changes,
                has_position=hospital is not None and hospital.lat is not None,
            )
        )  # fmt: skip
    counts = {
        a: sum(1 for r in out if r.action == a) for a in ("new", "update", "unchanged", "error")
    }
    return CheckResult(rows=out, ignored_columns=ignored, counts=counts)


async def apply(
    db: AsyncSession, rows: list[ImportRow], admin: User, ip: str | None
) -> ApplyResult:
    keys = Counter((r.name.lower(), r.city.lower()) for r in rows)
    repeated = sorted(r.line for r in rows if keys[(r.name.lower(), r.city.lower())] > 1)
    if repeated:
        raise ValidationFailedError(
            "The same hospital appears more than once", code="import_duplicates",
            details={"lines": repeated},
        )  # fmt: skip
    existing = await _existing(db, rows)
    for locked in existing.values():  # lock the rows being updated
        await db.refresh(locked, with_for_update=True)
    created = updated = unchanged = 0
    for row in rows:
        hospital = existing.get((row.name.lower(), row.city.lower()))
        if hospital is None:
            new = Hospital(
                id=uuid.uuid4(), status=HospitalStatus.ACTIVE, created_by_id=admin.id,
                **row.model_dump(exclude={"line"}),
            )  # fmt: skip
            db.add(new)
            audit.record(
                db, action="hospital.created", entity_type="hospital", entity_id=new.id,
                actor_id=admin.id, ip=ip,
                after={**row.model_dump(mode="json", exclude={"line"}), "via": "import"},
            )  # fmt: skip
            created += 1
            continue
        changes = _changes(row, hospital)
        if not changes:
            unchanged += 1
            continue
        before = {f: _plain(getattr(hospital, f)) for f in changes}
        for field in changes:
            if field == "status":
                hospital.status = HospitalStatus.ACTIVE
            else:
                setattr(hospital, field, getattr(row, field))
        audit.record(
            db, action="hospital.updated", entity_type="hospital", entity_id=hospital.id,
            actor_id=admin.id, ip=ip, before=before,
            after={**{f: _plain(getattr(hospital, f)) for f in changes}, "via": "import"},
        )  # fmt: skip
        updated += 1
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ConflictError(
            "A hospital in the file was added by someone else meanwhile; check the file again",
            code="hospital_exists",
        ) from None
    logger.info(
        "hospitals imported",
        # "created" is a reserved LogRecord attribute: prefix the counts.
        extra={"rows_created": created, "rows_updated": updated, "rows_unchanged": unchanged,
               "actor_id": str(admin.id)},
    )  # fmt: skip
    return ApplyResult(created=created, updated=updated, unchanged=unchanged)


def _plain(value: object) -> object:
    return value.value if isinstance(value, HospitalStatus) else value
