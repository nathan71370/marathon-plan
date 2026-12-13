from datetime import date

import pytest

from app.garmin.workout_builder import build_payload, content_hash
from app.models.domain import Plan, Week, Workout
from app.models.workout_structure import WorkoutStructure


def _plan() -> Plan:
    return Plan(
        id=1, name="Run In Lyon 2026", race_date=date(2026, 10, 4), race_name="r",
        goal_time="3h40-3h50", target_pace="5:10/km", vma_kmh=15.5, hr_max=199,
        zones_json={"Z2": {"bpm": [119, 149]}, "Z3": {"bpm": [149, 169]}},
        created_at="2026-04-16T09:00:00",
    )


def _week(number: int = 2) -> Week:
    return Week(
        id=number, plan_id=1, number=number,
        start_date=date(2026, 4, 20), end_date=date(2026, 4, 26),
        phase="Base", planned_km=45.0, notes=None,
    )


def _workout(kind: str, steps: list, distance_km: float = 9.0) -> Workout:
    return Workout(
        id=42, week_id=2, day_of_week=3,
        date=date(2026, 4, 22), original_date=date(2026, 4, 22),
        kind=kind, distance_km=distance_km, description="d",
        structure=WorkoutStructure.model_validate(
            {"kind": kind, "total_distance_km": distance_km, "steps": steps}
        ),
        status="planned", modified_at="2026-04-16T09:00:00",
    )


def test_payload_name_matches_spec_format():
    w = _workout("intervals", [
        {"type": "warmup", "distance_m": 2500, "target": {"kind": "hr_zone", "zone": "Z2"}},
    ])
    payload = build_payload(_plan(), _week(5), w)
    assert payload["workoutName"].startswith("S05 ")
    assert "intervals" in payload["workoutName"].lower()
    assert "9km" in payload["workoutName"]


def test_payload_has_running_sport():
    w = _workout("easy", [{"type": "active", "distance_m": 8000,
                           "target": {"kind": "hr_zone", "zone": "Z2"}}])
    payload = build_payload(_plan(), _week(), w)
    assert payload["sportType"]["sportTypeKey"] == "running"


def test_pace_target_produces_speed_range():
    w = _workout("tempo", [{"type": "active", "distance_m": 5000,
                            "target": {"kind": "pace", "value": "4:18"}}])
    payload = build_payload(_plan(), _week(), w)
    seg = payload["workoutSegments"][0]
    active = next(s for s in seg["workoutSteps"] if s["stepType"]["stepTypeKey"] == "interval")
    assert active["targetType"]["workoutTargetTypeKey"] == "pace.zone"
    assert 3.8 < active["targetValueOne"] < 3.95
    assert 3.8 < active["targetValueTwo"] < 3.95


def test_hr_zone_target_resolves_via_plan_zones():
    w = _workout("easy", [{"type": "active", "distance_m": 8000,
                           "target": {"kind": "hr_zone", "zone": "Z2"}}])
    payload = build_payload(_plan(), _week(), w)
    active = payload["workoutSegments"][0]["workoutSteps"][0]
    assert active["targetType"]["workoutTargetTypeKey"] == "heart.rate.zone"
    assert active["targetValueOne"] == 119
    assert active["targetValueTwo"] == 149


def test_repeat_step_expands_to_group():
    w = _workout("intervals", [
        {"type": "warmup", "distance_m": 2500, "target": {"kind": "hr_zone", "zone": "Z2"}},
        {"type": "interval_set", "reps": 6, "children": [
            {"type": "active", "distance_m": 1000, "target": {"kind": "pace", "value": "4:18"}},
            {"type": "recovery", "duration_s": 120,
             "target": {"kind": "effort", "label": "souple"}},
        ]},
        {"type": "cooldown", "distance_m": 2000, "target": {"kind": "hr_zone", "zone": "Z2"}},
    ])
    payload = build_payload(_plan(), _week(), w)
    steps = payload["workoutSegments"][0]["workoutSteps"]
    assert len(steps) == 3
    repeat = steps[1]
    assert repeat["type"] == "RepeatGroupDTO"
    assert repeat["numberOfIterations"] == 6
    assert len(repeat["workoutSteps"]) == 2


def test_effort_target_maps_to_no_target():
    w = _workout("easy", [{"type": "active", "distance_m": 8000,
                           "target": {"kind": "effort", "label": "easy"}}])
    payload = build_payload(_plan(), _week(), w)
    active = payload["workoutSegments"][0]["workoutSteps"][0]
    assert active["targetType"]["workoutTargetTypeKey"] == "no.target"


def test_content_hash_stable_across_calls():
    w = _workout("easy", [{"type": "active", "distance_m": 8000,
                           "target": {"kind": "hr_zone", "zone": "Z2"}}])
    h1 = content_hash(w)
    h2 = content_hash(w)
    assert h1 == h2
    assert len(h1) == 40


def test_content_hash_changes_when_date_changes():
    w1 = _workout("easy", [{"type": "active", "distance_m": 8000,
                            "target": {"kind": "hr_zone", "zone": "Z2"}}])
    w2 = w1.model_copy(update={"date": date(2026, 4, 23)})
    assert content_hash(w1) != content_hash(w2)


def test_content_hash_changes_when_structure_changes():
    w1 = _workout("easy", [{"type": "active", "distance_m": 8000,
                            "target": {"kind": "hr_zone", "zone": "Z2"}}])
    w2 = _workout("easy", [{"type": "active", "distance_m": 10000,
                            "target": {"kind": "hr_zone", "zone": "Z2"}}])
    assert content_hash(w1) != content_hash(w2)


def test_build_payload_raises_when_structure_is_none():
    w = Workout(
        id=99, week_id=1, day_of_week=1,
        date=date(2026, 4, 13), original_date=date(2026, 4, 13),
        kind="rest", distance_km=None, description="Repos",
        structure=None, status="planned", modified_at="2026-04-16T09:00:00",
    )
    with pytest.raises(ValueError, match="no structure"):
        build_payload(_plan(), _week(), w)


def test_hr_range_target_maps_directly_to_bpm():
    w = _workout("easy", [{"type": "active", "distance_m": 8000,
                           "target": {"kind": "hr_range", "min": 135, "max": 150}}])
    payload = build_payload(_plan(), _week(), w)
    active = payload["workoutSegments"][0]["workoutSteps"][0]
    assert active["targetType"]["workoutTargetTypeKey"] == "heart.rate.zone"
    assert active["targetValueOne"] == 135
    assert active["targetValueTwo"] == 150
