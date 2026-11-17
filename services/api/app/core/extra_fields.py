"""Admin-defined extra questions on the field forms (E12-15).

Definitions live in ``app_settings`` (key ``extra_fields``) and are edited on the Settings screen.
Answers are sent with a registration or a verification as ``extra = {key: value}``, checked here
against the definitions in force, and stored in the ``extra`` JSON column of the console
(registration answers) and of the visit. Reading endpoints return answers with their labels, so
anyone who can see a console can read them without access to Settings.
"""

from __future__ import annotations

import math
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ValidationFailedError
from app.core.rules import setting
from app.core.schemas import ApiModel

Form = Literal["registration", "verification"]
Answer = str | float | bool
TEXT_MAX = 200


class ExtraAnswer(ApiModel):
    key: str
    label: str
    value: Answer


async def definitions(db: AsyncSession) -> list[dict[str, Any]]:
    raw = (await setting(db, "extra_fields")).get("fields", [])
    return [f for f in raw if isinstance(f, dict) and f.get("key")] if isinstance(raw, list) else []


def for_form(defs: list[dict[str, Any]], form: Form) -> list[dict[str, Any]]:
    return [f for f in defs if f.get("active", True) and f.get("where") in (form, "both")]


Checked = tuple[Answer | None, str | None]  # stored value, or an error in plain words


def _text(_: dict[str, Any], value: Any) -> Checked:
    if not isinstance(value, str):
        return None, "should be text"
    text = value.strip()
    if len(text) > TEXT_MAX:
        return None, f"at most {TEXT_MAX} characters"
    return text or None, None


def _number(field: dict[str, Any], value: Any) -> Checked:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None, "should be a number"
    low, high = field.get("min"), field.get("max")
    if (low is not None and value < low) or (high is not None and value > high):
        return None, f"should be between {_num(low)} and {_num(high)}"
    return float(value), None


def _yes_no(_: dict[str, Any], value: Any) -> Checked:
    return (value, None) if isinstance(value, bool) else (None, "should be yes or no")


def _choice(field: dict[str, Any], value: Any) -> Checked:
    return (
        (value, None)
        if value in (field.get("options") or [])
        else (None, "is not one of the choices")
    )


def _num(value: float | None) -> str:
    return "…" if value is None else f"{value:g}"


_CHECKS = {"text": _text, "number": _number, "yes_no": _yes_no, "choice": _choice}


def _clean(field: dict[str, Any], value: Any) -> Checked:
    check = _CHECKS.get(str(field.get("type")))
    return check(field, value) if check else (None, "can't be answered")


def check_answers(
    defs: list[dict[str, Any]], form: Form, answers: dict[str, Any] | None
) -> dict[str, Answer]:
    """Validate the answers for this form; raise one 422 listing every problem."""
    answers = answers or {}
    fields = {f["key"]: f for f in for_form(defs, form)}
    problems = [
        {"field": f"extra.{key}", "message": "This question is not on the form"}
        for key in answers
        if key not in fields
    ]
    cleaned: dict[str, Answer] = {}
    for key, field in fields.items():
        value = answers.get(key)
        if value is not None:
            stored, error = _clean(field, value)
            if error:
                problems.append({"field": f"extra.{key}", "message": f"{field['label']}: {error}"})
                continue
            if stored is not None:
                cleaned[key] = stored
        if field.get("required") and key not in cleaned:
            problems.append({"field": f"extra.{key}", "message": f"{field['label']}: required"})
    if problems:
        raise ValidationFailedError("Some extra questions need attention", details=problems)
    return cleaned


def labelled(defs: list[dict[str, Any]], answers: dict[str, Any] | None) -> list[ExtraAnswer]:
    """Answers in the order of the definitions, with their labels (removed questions last)."""
    answers = answers or {}
    labels = {f["key"]: str(f.get("label") or f["key"]) for f in defs}
    order = [f["key"] for f in defs] + sorted(k for k in answers if k not in labels)
    return [
        ExtraAnswer(key=k, label=labels.get(k, k.replace("_", " ")), value=answers[k])
        for k in order
        if k in answers and isinstance(answers[k], str | int | float | bool)
    ]
