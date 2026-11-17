"""Validation rules and outcome (E11-1, E11-3, E11-5, E11-6): every boundary, as pure functions."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from app.core.rules import VerificationRules
from app.models.enums import Condition, EntryMethod, VisitStatus
from app.modules.validation.rules import (
    RuleResult,
    VisitContext,
    condition,
    distance_m,
    entry_method,
    evaluate,
    geo_fence,
    gps_accuracy,
    human_distance,
    location_change,
    manual_entries,
    outcome,
    photo_freshness,
    photo_quality,
    photo_reused,
    serial_matches,
)

NOW = datetime(2026, 11, 6, 10, 0, tzinfo=UTC)
BASE = (18.5204, 73.8567)  # Pune
M_PER_DEG_LAT = 111_194.9  # metres per degree of latitude on the haversine sphere


def north(metres: float) -> tuple[float, float]:
    return BASE[0] + metres / M_PER_DEG_LAT, BASE[1]


def ctx(**changes: object) -> VisitContext:
    base = VisitContext(
        baseline_lat=BASE[0],
        baseline_lng=BASE[1],
        geofence_radius_m=None,
        floor="2",
        room="Cath Lab 1",
        lat=BASE[0],
        lng=BASE[1],
        accuracy_m=10.0,
        new_floor="2",
        new_room="Cath Lab 1",
        condition=Condition.GOOD,
        photo_checks={"result": {"blur_ok": True, "brightness_ok": True, "duplicate": None}},
        photo_uploaded_at=NOW - timedelta(minutes=5),
        now=NOW,
        rules=VerificationRules(),
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def at(metres: float, accuracy: float, **changes: object) -> VisitContext:
    lat, lng = north(metres)
    return ctx(lat=lat, lng=lng, accuracy_m=accuracy, **changes)


def test_distance_and_formatting() -> None:
    assert distance_m(*BASE, *BASE) == 0
    assert distance_m(*BASE, *north(250)) == pytest.approx(250, abs=0.5)
    # Pune → Mumbai (Lilavati, Bandra): ~122 km great-circle.
    assert distance_m(*BASE, 19.0510, 72.8290) == pytest.approx(122_000, rel=0.03)
    assert human_distance(340.4) == "340 m"
    assert human_distance(2049) == "2.0 km"


@pytest.mark.parametrize(
    ("metres", "accuracy", "expected"),
    [
        (0, 10, "pass"),
        (50, 10, "pass"),
        (89.9, 10, "pass"),  # distance + accuracy just inside 100 m
        (95, 10, "warn"),  # circle straddles the fence: uncertain
        (109.5, 10, "warn"),  # outside, but within the accuracy: uncertain
        (110.1, 10, "fail"),  # distance - accuracy beyond 100 m: definitely outside
        (2000, 50, "fail"),
        (60, 80, "warn"),  # very poor accuracy near the fence: can't tell
    ],
)
def test_accuracy_aware_geo_fence(metres: float, accuracy: float, expected: str) -> None:
    result = geo_fence(at(metres, accuracy))
    assert result.result == expected
    assert result.details["radius_m"] == 100.0
    assert result.details["distance_m"] == pytest.approx(metres, abs=0.5)


def test_geo_fence_messages_and_custom_radius() -> None:
    far = geo_fence(at(2000, 20))
    assert far.message == "You are 2.0 km from where this console was registered (allowed 100 m)."
    uncertain = geo_fence(at(95, 10))
    assert "uncertain" in uncertain.message and "± 10 m" in uncertain.message
    assert geo_fence(at(300, 10, geofence_radius_m=500.0)).result == "pass"
    configured = geo_fence(at(150, 10, rules=VerificationRules(default_radius_m=200)))
    assert configured.result == "pass"
    no_baseline = geo_fence(ctx(baseline_lat=None, baseline_lng=None))
    assert no_baseline.result == "warn"


@pytest.mark.parametrize(("accuracy", "expected"), [(5, "pass"), (50, "pass"), (50.1, "warn")])
def test_gps_accuracy(accuracy: float, expected: str) -> None:
    assert gps_accuracy(ctx(accuracy_m=accuracy)).result == expected


def test_location_change() -> None:
    assert location_change(ctx(new_floor=" 2 ", new_room="cath lab 1")).result == "pass"
    assert location_change(ctx(floor=None, new_floor="")).result == "pass"
    moved = location_change(ctx(new_floor="3"))
    assert moved.result == "warn"
    assert moved.message == "Floor changed from 2 to 3. An administrator will confirm the change."
    both = location_change(ctx(new_floor="3", new_room=None))
    assert both.details["changes"] == {
        "floor": {"from": "2", "to": "3"},
        "room": {"from": "Cath Lab 1", "to": None},
    }
    assert "Room changed from Cath Lab 1 to —" in both.message


def test_photo_rules() -> None:
    blurry = {"result": {"blur_ok": False, "brightness_ok": True, "duplicate": None}}
    assert photo_quality(ctx(photo_checks=blurry)).message == "The photo is blurry."
    bad = {"result": {"blur_ok": False, "brightness_ok": False, "duplicate": None}}
    assert photo_quality(ctx(photo_checks=bad)).message == (
        "The photo is blurry and too dark or too bright."
    )
    reused = {"result": {"blur_ok": True, "brightness_ok": True,
                         "duplicate": {"image_id": "x", "exact": True, "distance": 0}}}  # fmt: skip
    assert photo_reused(ctx(photo_checks=reused)).result == "fail"
    assert photo_reused(ctx()).result == "pass"


@pytest.mark.parametrize(("minutes", "expected"), [(1, "pass"), (30, "pass"), (31, "warn")])
def test_photo_freshness(minutes: int, expected: str) -> None:
    result = photo_freshness(ctx(photo_uploaded_at=NOW - timedelta(minutes=minutes)))
    assert result.result == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(Condition.GOOD, "pass"), (Condition.NEEDS_SERVICE, "warn"), (Condition.DAMAGED, "warn")],
)
def test_condition(value: Condition, expected: str) -> None:
    assert condition(ctx(condition=value)).result == expected


def test_outcome_worst_result_decides() -> None:
    ok = RuleResult("a", "pass", "")
    warn = RuleResult("b", "warn", "w")
    fail = RuleResult("c", "fail", "f")
    assert outcome([ok, ok]) == VisitStatus.VERIFIED
    assert outcome([ok, warn]) == VisitStatus.NEEDS_REVIEW
    assert outcome([warn, fail, ok]) == VisitStatus.EXCEPTION


def test_a_clean_visit_passes_every_rule() -> None:
    results = evaluate(ctx())
    assert {r.rule for r in results} == {
        "entry_method", "manual_entries", "geo_fence", "gps_accuracy", "photo_reused",
        "photo_quality", "photo_freshness", "location_change", "condition",
    }  # fmt: skip
    assert all(r.result == "pass" for r in results)
    assert outcome(results) == VisitStatus.VERIFIED


def test_serial_matching_ignores_case_spaces_and_dashes() -> None:
    assert serial_matches("ab-53941", "AB 53941") is True
    assert serial_matches("53942", "53941") is False
    assert serial_matches(None, "53941") is None
    assert serial_matches("", "53941") is None


@pytest.mark.parametrize(
    ("method", "match", "expected"),
    [
        (EntryMethod.NFC, None, "pass"),
        (EntryMethod.LABEL_SCAN, True, "warn"),  # tag needs replacing
        (EntryMethod.LABEL_SCAN, None, "warn"),  # label unreadable on the server
        (EntryMethod.LABEL_SCAN, False, "fail"),  # label of another console
        (EntryMethod.MANUAL, None, "warn"),
    ],
)
def test_entry_method(method: EntryMethod, match: bool | None, expected: str) -> None:
    result = entry_method(
        ctx(entry_method=method, serial_match=match, label_serial="X1", manual_reason="Tag missing")
    )
    assert result.result == expected
    assert result.details["entry_method"] == method.value


@pytest.mark.parametrize(
    ("by_user", "on_console", "expected"),
    [(0, 0, "pass"), (1, 0, "fail"), (0, 1, "fail"), (3, 3, "fail")],
)
def test_repeated_manual_entries(by_user: int, on_console: int, expected: str) -> None:
    result = manual_entries(
        ctx(entry_method=EntryMethod.MANUAL, manual_by_user=by_user, manual_on_console=on_console)
    )
    assert result.result == expected


def test_manual_entry_limit_comes_from_settings() -> None:
    lenient = VerificationRules(max_manual_entries=3, manual_window_days=14)
    two = ctx(entry_method=EntryMethod.MANUAL, manual_by_user=1, rules=lenient)
    assert manual_entries(two).result == "pass"
    three = manual_entries(replace(two, manual_by_user=2))
    assert three.message == "You have chosen 3 consoles from the nearby list in the last 14 days."
    assert manual_entries(ctx(manual_by_user=9)).result == "pass"  # NFC visits never count
