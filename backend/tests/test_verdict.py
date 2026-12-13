from datetime import datetime, timezone

import pytest

from app.garmin.verdict import (
    compute_verdict,
    extract_target_pace_range,
    extract_target_zone,
)
from app.models.activity import Activity


def _activity(**kw) -> Activity:
    defaults = dict(
        id="A",
        start_time=datetime(2026, 4, 17, 7, 0, tzinfo=timezone.utc),
        type="running",
        distance_m=10000,
        duration_s=3600,
        avg_pace_s_per_km=360,
        avg_hr=145,
        max_hr=168,
        avg_cadence_spm=172,
        hr_drift_pct=0.03,
    )
    defaults.update(kw)
    return Activity(**defaults)


def _workout_pace_range_10k(min_str: str, max_str: str):
    """Build a real Workout with a single active step targeting a pace range."""
    from app.models.domain import Workout
    from app.models.workout_structure import WorkoutStructure
    structure = WorkoutStructure(
        kind="tempo",
        total_distance_km=10.0,
        steps=[
            {"type": "active", "distance_m": 10000,
             "target": {"kind": "pace_range", "min": min_str, "max": max_str}},
        ],
    )
    return Workout(
        id=1, week_id=1, day_of_week=3,
        date=datetime(2026, 4, 17).date(),
        original_date=datetime(2026, 4, 17).date(),
        kind="tempo",
        distance_km=10.0,
        description="tempo 10km",
        structure=structure,
        status="planned",
        modified_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def _workout_hr_zone_easy():
    from app.models.domain import Workout
    from app.models.workout_structure import WorkoutStructure
    structure = WorkoutStructure(
        kind="easy",
        total_distance_km=8.0,
        steps=[
            {"type": "active", "distance_m": 8000,
             "target": {"kind": "hr_zone", "zone": "Z2"}},
        ],
    )
    return Workout(
        id=2, week_id=1, day_of_week=4,
        date=datetime(2026, 4, 17).date(),
        original_date=datetime(2026, 4, 17).date(),
        kind="easy",
        distance_km=8.0,
        description="easy 8km",
        structure=structure,
        status="planned",
        modified_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def _workout_no_structure():
    from app.models.domain import Workout
    return Workout(
        id=3, week_id=1, day_of_week=1,
        date=datetime(2026, 4, 17).date(),
        original_date=datetime(2026, 4, 17).date(),
        kind="easy",
        distance_km=5.0,
        description="easy 5km no structure",
        structure=None,
        status="planned",
        modified_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


ZONES = {
    "Z1": {"bpm": [0, 119]},
    "Z2": {"bpm": [119, 149]},
    "Z3": {"bpm": [150, 164]},
    "Z4": {"bpm": [165, 179]},
    "Z5": {"bpm": [180, 220]},
}


def test_verdict_clean_when_pace_on_target_and_drift_ok():
    w = _workout_pace_range_10k("5:50", "6:10")
    a = _activity(avg_pace_s_per_km=360, hr_drift_pct=0.03)
    v = compute_verdict(a, w, zones=ZONES)
    assert v.verdict == "propre"
    assert v.severity == 0
    assert any("Pace dans la cible" in m for m in v.messages)


def test_verdict_too_fast_warns():
    w = _workout_pace_range_10k("5:50", "6:10")
    a = _activity(avg_pace_s_per_km=335)   # 335 < 350-10
    v = compute_verdict(a, w, zones=ZONES)
    assert v.severity >= 1
    assert any("rapide" in m.lower() for m in v.messages)


def test_verdict_too_slow_warns():
    w = _workout_pace_range_10k("5:50", "6:10")
    a = _activity(avg_pace_s_per_km=400)   # 400 > 370+15
    v = compute_verdict(a, w, zones=ZONES)
    assert v.severity >= 1
    assert any("lent" in m.lower() for m in v.messages)


def test_verdict_drift_notable_is_severity_2():
    w = _workout_pace_range_10k("5:50", "6:10")
    a = _activity(hr_drift_pct=0.10)
    v = compute_verdict(a, w, zones=ZONES)
    assert v.severity == 2
    assert v.verdict == "notable"
    assert any("dérive" in m.lower() for m in v.messages)


def test_verdict_hr_zone_exceeded_warns():
    w = _workout_hr_zone_easy()
    a = _activity(avg_hr=160)   # Z2 upper = 149 → over
    v = compute_verdict(a, w, zones=ZONES)
    assert v.severity >= 1
    assert any("Z2" in m for m in v.messages)


def test_verdict_low_cadence_warns():
    w = _workout_pace_range_10k("5:50", "6:10")
    a = _activity(avg_cadence_spm=158)
    v = compute_verdict(a, w, zones=ZONES)
    assert v.severity >= 1
    assert any("cadence" in m.lower() for m in v.messages)


def test_verdict_no_structure_returns_clean():
    w = _workout_no_structure()
    a = _activity()
    v = compute_verdict(a, w, zones=ZONES)
    assert v.verdict == "propre"


def test_extract_target_pace_range_from_single_pace():
    """A single pace target is widened by ±2 s/km (matches the Garmin push)."""
    w = _workout_pace_range_10k("5:50", "6:10")   # pace_range directly
    r = extract_target_pace_range(w)
    assert r == (350, 370)   # 5:50, 6:10


def test_extract_target_pace_handles_kind_pace():
    from app.models.domain import Workout
    from app.models.workout_structure import WorkoutStructure
    structure = WorkoutStructure(
        kind="intervals",
        total_distance_km=10.0,
        steps=[
            {"type": "active", "distance_m": 1000,
             "target": {"kind": "pace", "value": "4:18"}},
        ],
    )
    w = Workout(
        id=99, week_id=1, day_of_week=3,
        date=datetime(2026, 4, 17).date(),
        original_date=datetime(2026, 4, 17).date(),
        kind="intervals", distance_km=10.0, description="", structure=structure,
        status="planned", modified_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    r = extract_target_pace_range(w)
    assert r == (258 - 2, 258 + 2)   # 4:18 = 258 s


def test_extract_target_zone_reads_first_active_step():
    w = _workout_hr_zone_easy()
    assert extract_target_zone(w) == "Z2"


def test_compute_verdict_flattens_interval_sets():
    """If the workout wraps the active step in a RepeatStep, the extractors still work."""
    from app.models.domain import Workout
    from app.models.workout_structure import WorkoutStructure
    structure = WorkoutStructure(
        kind="intervals",
        total_distance_km=9.0,
        steps=[
            {"type": "warmup", "distance_m": 2000,
             "target": {"kind": "hr_zone", "zone": "Z2"}},
            {"type": "interval_set", "reps": 6, "children": [
                {"type": "active", "distance_m": 1000,
                 "target": {"kind": "pace", "value": "4:18"}},
                {"type": "recovery", "duration_s": 120,
                 "target": {"kind": "effort", "label": "souple"}},
            ]},
            {"type": "cooldown", "distance_m": 1000,
             "target": {"kind": "hr_zone", "zone": "Z2"}},
        ],
    )
    w = Workout(
        id=100, week_id=1, day_of_week=3,
        date=datetime(2026, 4, 17).date(),
        original_date=datetime(2026, 4, 17).date(),
        kind="intervals", distance_km=9.0, description="", structure=structure,
        status="planned", modified_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    r = extract_target_pace_range(w)
    assert r == (256, 260)   # 4:18 ±2s


def test_parse_pace_raises_on_malformed_string():
    from app.garmin.verdict import _parse_pace
    with pytest.raises(ValueError):
        _parse_pace("garbage")


def test_verdict_combined_severity_max_wins():
    """When multiple signals trip, severity is the max across all of them."""
    from app.garmin.verdict import MSG_CADENCE_LOW, MSG_DRIFT_HIGH
    w = _workout_pace_range_10k("5:50", "6:10")
    a = _activity(
        avg_pace_s_per_km=360,   # on target
        hr_drift_pct=0.12,        # severity 2
        avg_cadence_spm=158,      # severity 1
    )
    v = compute_verdict(a, w, zones=ZONES)
    assert v.severity == 2
    assert v.verdict == "notable"
    assert MSG_DRIFT_HIGH in v.messages
    assert MSG_CADENCE_LOW in v.messages


def test_verdict_no_structure_with_ok_drift_emits_only_drift_ok():
    """No structure → no pace/zone signals, but drift & cadence still apply."""
    from app.garmin.verdict import MSG_DRIFT_OK
    w = _workout_no_structure()
    a = _activity(hr_drift_pct=0.03)
    v = compute_verdict(a, w, zones=ZONES)
    assert v.severity == 0
    assert v.verdict == "propre"
    assert v.messages == [MSG_DRIFT_OK]
