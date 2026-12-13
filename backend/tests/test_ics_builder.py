from datetime import date, timedelta
from pathlib import Path

from app.ics_builder import build_calendar
from app.models.domain import Plan, Week, Workout
from app.models.workout_structure import WorkoutStructure


def _make_plan() -> Plan:
    return Plan(
        id=1,
        name="Run In Lyon 2026",
        race_date=date(2026, 10, 4),
        race_name="Run In Lyon",
        goal_time="3h40-3h50",
        target_pace="5:10/km",
        vma_kmh=15.5,
        hr_max=199,
        zones_json={"Z2": {"bpm": [119, 149], "pace": ["5:40", "6:10"]}},
        created_at="2026-04-16T09:00:00",
    )


def _make_week() -> Week:
    return Week(
        id=1, plan_id=1, number=1,
        start_date=date(2026, 4, 13), end_date=date(2026, 4, 19),
        phase="Base", planned_km=45, notes="Semaine en cours",
    )


def _make_workout(kind: str, dow: int, iso_date: str, distance_km: float | None = 10.0) -> Workout:
    structure = None
    if kind != "rest" and distance_km:
        structure = WorkoutStructure.model_validate({
            "kind": kind, "total_distance_km": distance_km, "estimated_duration_s": 3600,
            "steps": [{"type": "active", "distance_m": int(distance_km * 1000),
                       "target": {"kind": "hr_zone", "zone": "Z2"}}],
        })
    return Workout(
        id=dow, week_id=1, day_of_week=dow,
        date=date.fromisoformat(iso_date), original_date=date.fromisoformat(iso_date),
        kind=kind, distance_km=distance_km,
        description=f"Workout {kind}", structure=structure,
        status="planned", modified_at="2026-04-16T09:00:00",
    )


def test_calendar_has_right_header():
    plan = _make_plan()
    ics = build_calendar(plan, [], time_hhmm="17:30", tz="Europe/Paris")
    assert "BEGIN:VCALENDAR" in ics
    assert "VERSION:2.0" in ics
    assert "X-WR-CALNAME:Marathon · Run In Lyon 2026" in ics
    assert "X-WR-TIMEZONE:Europe/Paris" in ics
    assert "REFRESH-INTERVAL;VALUE=DURATION:PT1H" in ics
    assert ics.strip().endswith("END:VCALENDAR")


def test_calendar_skips_rest_days():
    plan = _make_plan()
    week = _make_week()
    workouts = [
        _make_workout("easy", 1, "2026-04-14", 10.0),
        _make_workout("rest", 2, "2026-04-15", None),  # skipped
        _make_workout("intervals", 3, "2026-04-16", 9.0),
    ]
    ics = build_calendar(plan, [(week, workouts)], time_hhmm="17:30", tz="Europe/Paris")
    # 2 VEVENT blocks expected (easy + intervals, rest is skipped)
    assert ics.count("BEGIN:VEVENT") == 2


def test_calendar_event_start_is_1730_local():
    plan = _make_plan()
    week = _make_week()
    workouts = [_make_workout("easy", 1, "2026-04-14", 10.0)]
    ics = build_calendar(plan, [(week, workouts)], time_hhmm="17:30", tz="Europe/Paris")
    assert "DTSTART;TZID=Europe/Paris:20260414T173000" in ics


def test_calendar_event_duration_matches_estimated():
    plan = _make_plan()
    week = _make_week()
    # estimated_duration_s = 3600 → 1h event
    workouts = [_make_workout("easy", 1, "2026-04-14", 10.0)]
    ics = build_calendar(plan, [(week, workouts)], time_hhmm="17:30", tz="Europe/Paris")
    # DTEND = DTSTART + 3600s = 18:30
    assert "DTEND;TZID=Europe/Paris:20260414T183000" in ics


def test_calendar_event_has_summary_and_description():
    plan = _make_plan()
    week = _make_week()
    workouts = [_make_workout("long_run", 5, "2026-04-18", 19.0)]
    ics = build_calendar(plan, [(week, workouts)], time_hhmm="17:30", tz="Europe/Paris")
    assert "SUMMARY:Long Run · 19 km" in ics
    # description pulled from workout.description
    assert "DESCRIPTION:" in ics


def test_calendar_event_has_stable_uid():
    plan = _make_plan()
    week = _make_week()
    workouts = [_make_workout("easy", 1, "2026-04-14", 10.0)]
    ics1 = build_calendar(plan, [(week, workouts)], time_hhmm="17:30", tz="Europe/Paris")
    ics2 = build_calendar(plan, [(week, workouts)], time_hhmm="17:30", tz="Europe/Paris")
    # UID must be stable across generations so iOS updates events instead of duplicating
    assert "UID:workout-1@marathon-plan.local" in ics1
    assert "UID:workout-1@marathon-plan.local" in ics2
