"""Sorting for list endpoints (E1-7): ``sort=field`` (ascending) or ``sort=-field`` (descending).

Only allow-listed columns can be sorted on; anything else is a 422. Ties are broken by the id so
pages never overlap or skip rows. NULLs sort last in both directions.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Select, SQLColumnExpression

from app.core.errors import ValidationFailedError


def apply_sort(
    stmt: Select[Any],
    sort: str | None,
    allowed: Mapping[str, SQLColumnExpression[Any]],
    default: str,
    tiebreak: SQLColumnExpression[Any],
) -> Select[Any]:
    key = (sort or default).strip()
    descending = key.startswith("-")
    name = key.lstrip("-")
    column = allowed.get(name)
    if column is None:
        raise ValidationFailedError(
            "Request validation failed",
            details=[{"field": "sort", "message": f"Sort by one of: {', '.join(sorted(allowed))}"}],
        )
    ordered = column.desc().nulls_last() if descending else column.asc().nulls_last()
    return stmt.order_by(ordered, tiebreak.desc() if descending else tiebreak.asc())
