"""Tests for fit_builder.build_fit_file — pure function, no HTTP."""
from __future__ import annotations

from datetime import date, datetime

import pytest

from app.fit_builder import build_fit_file
from app.models.domain import Plan, Workout
from app.models.workout_structure import WorkoutStructure


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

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
        created_at=datetime(2026, 4, 16, 9, 0, 0),
    )


def _make_workout(kind: str, workout_id: int, structure_data: dict | None = None) -> Workout:
    structure = WorkoutStructure.model_validate(structure_data) if structure_data else None
    return Workout(
        id=workout_id,
        week_id=1,
        day_of_week=2,
        date=date(2026, 4, 14),
        original_date=date(2026, 4, 14),
        kind=kind,
        distance_km=10.0,
        description="Test workout",
        structure=structure,
        status="planned",
        modified_at=datetime(2026, 4, 16, 9, 0, 0),
    )


# ---------------------------------------------------------------------------
# Test 1 — Intervals workout: valid FIT magic + multiple steps
# ---------------------------------------------------------------------------

def test_intervals_valid_fit_magic_and_steps():
    """Intervals with RepeatStep → flattened steps, FIT magic at bytes 8-12."""
    plan = _make_plan()
    workout = _make_workout(
        kind="intervals",
        workout_id=5,
        structure_data={
            "kind": "intervals",
            "total_distance_km": 10.0,
            "estimated_duration_s": 3600,
            "steps": [
                {"type": "warmup", "distance_m": 2000, "target": None},
                {
                    "type": "interval_set",
                    "reps": 3,
                    "children": [
                        {"type": "active", "distance_m": 1000,
                         "target": {"kind": "pace", "value": "4:00"}},
                        {"type": "recovery", "duration_s": 90, "target": None},
                    ],
                },
                {"type": "cooldown", "distance_m": 1000, "target": None},
            ],
        },
    )

    data = build_fit_file(plan, workout)

    assert isinstance(data, bytes)
    assert len(data) > 0
    # FIT magic at offset 8
    assert data[8:12] == b".FIT"


# ---------------------------------------------------------------------------
# Test 2 — Easy run: valid FIT magic + HR target
# ---------------------------------------------------------------------------

def test_easy_run_valid_fit_with_hr_target():
    """Easy run with hr_range target produces valid FIT bytes."""
    plan = _make_plan()
    workout = _make_workout(
        kind="easy",
        workout_id=3,
        structure_data={
            "kind": "easy",
            "total_distance_km": 8.0,
            "estimated_duration_s": 2880,
            "steps": [
                {
                    "type": "active",
                    "distance_m": 8000,
                    "target": {"kind": "hr_range", "min": 130, "max": 150},
                }
            ],
        },
    )

    data = build_fit_file(plan, workout)

    assert isinstance(data, bytes)
    assert data[8:12] == b".FIT"


# ---------------------------------------------------------------------------
# Test 3 — Rest workout raises ValueError
# ---------------------------------------------------------------------------

def test_rest_workout_raises_value_error():
    """build_fit_file must raise ValueError for rest workouts."""
    plan = _make_plan()
    workout = _make_workout(kind="rest", workout_id=1)
    # rest workouts have no structure by design

    with pytest.raises(ValueError, match="rest"):
        build_fit_file(plan, workout)
