from datetime import datetime, timezone
from app.models.activity import Activity, Split, Verdict


def test_split_roundtrip():
    s = Split(km=1, pace_s_per_km=350, avg_hr=142)
    assert s.model_dump() == {"km": 1, "pace_s_per_km": 350, "avg_hr": 142, "duration_s": None}


def test_verdict_severity_clamped():
    v = Verdict(verdict="propre", severity=0, messages=["Pace dans la cible."])
    assert v.severity == 0
    assert v.verdict == "propre"


def test_activity_minimal():
    a = Activity(
        id="12345",
        workout_id=None,
        start_time=datetime(2026, 4, 17, 7, 0, tzinfo=timezone.utc),
        type="running",
        distance_m=10000,
        duration_s=3600,
        avg_pace_s_per_km=360,
    )
    assert a.id == "12345"
    assert a.hr_zones == {}
    assert a.splits == []
    assert a.verdict is None
    assert a.hr_drift_pct is None
