import json
from pathlib import Path

from app.garmin.activity_parser import parse_activity

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str):
    return json.loads((FIXTURES / name).read_text())


def test_parse_activity_rich_fixture():
    a = parse_activity(
        activity_id="987654321",
        detail=_load("activity_detail.json"),
        splits=_load("activity_splits.json"),
        hr_zones=_load("activity_hr_zones.json"),
    )
    assert a.id == "987654321"
    assert a.type == "running"
    assert a.distance_m == 10500
    assert a.duration_s == 3780
    assert a.avg_pace_s_per_km == 360   # 3780 / 10.5
    assert a.avg_hr == 148
    assert a.max_hr == 172
    assert a.avg_cadence_spm == 174
    assert a.avg_stride_length_cm == 124
    assert a.avg_gct_ms == 248
    assert a.avg_vertical_osc_mm == 78
    assert a.avg_vertical_ratio == 6.3
    assert a.avg_power_w == 285
    assert a.calories == 640
    assert a.elevation_gain_m == 45
    assert a.training_effect_aerobic == 3.4
    assert a.training_effect_anaerobic == 0.5
    assert a.hr_zones == {"z1": 30, "z2": 3200, "z3": 550, "z4": 0, "z5": 0}
    assert len(a.splits) == 11
    assert a.splits[0].km == 1
    assert a.splits[0].pace_s_per_km == 355
    assert a.splits[0].avg_hr == 142


def test_parse_activity_tolerates_missing_fields():
    a = parse_activity(
        activity_id="42",
        detail={
            "summaryDTO": {
                "startTimeGMT": "2026-04-10T09:30:00.0",
                "distance": 5000.0,
                "duration": 1800.0,
                "averageSpeed": 2.7778,
            },
            "activityTypeDTO": {"typeKey": "treadmill_running"},
        },
        splits={},
        hr_zones=[],
    )
    assert a.id == "42"
    assert a.type == "treadmill_running"
    assert a.avg_hr is None
    assert a.avg_cadence_spm is None
    assert a.hr_zones == {}
    assert a.splits == []


def test_parse_activity_zero_distance_avoids_div_by_zero():
    a = parse_activity(
        activity_id="43",
        detail={
            "summaryDTO": {
                "startTimeGMT": "2026-04-10T09:30:00.0",
                "distance": 0.0,
                "duration": 0.0,
                "averageSpeed": 0.0,
            },
            "activityTypeDTO": {"typeKey": "running"},
        },
        splits={},
        hr_zones=[],
    )
    assert a.distance_m == 0
    assert a.duration_s == 0
    assert a.avg_pace_s_per_km == 0


def test_parse_activity_missing_activity_type_defaults_to_running():
    a = parse_activity(
        activity_id="44",
        detail={"summaryDTO": {"startTimeGMT": "2026-04-10T09:30:00.0",
                               "distance": 1000.0, "duration": 400.0,
                               "averageSpeed": 2.5}},
        splits={},
        hr_zones=[],
    )
    assert a.type == "running"


def test_parse_activity_split_with_null_hr():
    a = parse_activity(
        activity_id="45",
        detail={"summaryDTO": {"startTimeGMT": "2026-04-10T09:30:00.0",
                               "distance": 2000.0, "duration": 800.0,
                               "averageSpeed": 2.5},
                "activityTypeDTO": {"typeKey": "running"}},
        splits={"lapDTOs": [
            {"distance": 1000.0, "duration": 400.0, "averageHR": None},
            {"distance": 1000.0, "duration": 400.0},  # no averageHR key
        ]},
        hr_zones=[],
    )
    assert len(a.splits) == 2
    assert a.splits[0].avg_hr is None
    assert a.splits[1].avg_hr is None


from datetime import datetime, timezone


def test_parse_activity_tolerates_non_numeric_distance_and_duration():
    a = parse_activity(
        activity_id="X1",
        detail={
            "summaryDTO": {
                "startTimeGMT": "2026-04-10T09:30:00.0",
                "distance": "garbage",
                "duration": None,
                "averageSpeed": 2.5,
            },
            "activityTypeDTO": {"typeKey": "running"},
        },
        splits={"lapDTOs": [{"distance": "oops", "duration": "nope", "averageHR": 140}]},
        hr_zones=[],
    )
    assert a.distance_m == 0
    assert a.duration_s == 0
    assert a.avg_pace_s_per_km == 0
    assert a.splits[0].pace_s_per_km == 0
    assert a.splits[0].avg_hr == 140   # still parsed


def test_parse_activity_tolerates_none_payloads():
    a = parse_activity(activity_id="X2", detail=None, splits=None, hr_zones=None)  # type: ignore[arg-type]
    assert a.id == "X2"
    assert a.type == "running"
    assert a.distance_m == 0
    assert a.duration_s == 0
    assert a.hr_zones == {}
    assert a.splits == []


def test_start_time_utc_fallback_is_injectable():
    from app.garmin.activity_parser import _start_time_utc
    fixed = datetime(2020, 1, 1, 12, 0, tzinfo=timezone.utc)
    result = _start_time_utc(None, now=lambda: fixed)
    assert result == fixed
    # And on garbage input
    result2 = _start_time_utc("not a date", now=lambda: fixed)
    assert result2 == fixed


def test_parse_hr_zones_tolerates_non_numeric():
    a = parse_activity(
        activity_id="X3",
        detail={"summaryDTO": {"startTimeGMT": "2026-04-10T09:30:00.0",
                               "distance": 1000.0, "duration": 400.0,
                               "averageSpeed": 2.5},
                "activityTypeDTO": {"typeKey": "running"}},
        splits={},
        hr_zones=[
            {"zoneNumber": "1", "secsInZone": "30"},    # strings
            {"zoneNumber": 2, "secsInZone": "nope"},    # bad secs
            {"zoneNumber": None, "secsInZone": 100},    # missing zone
            {"zoneNumber": 3, "secsInZone": 50.7},      # float
        ],
    )
    assert a.hr_zones == {"z1": 30, "z3": 51}
