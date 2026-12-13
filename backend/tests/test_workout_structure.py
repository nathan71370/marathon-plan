# backend/tests/test_workout_structure.py
import pytest
from pydantic import ValidationError
from app.models.workout_structure import WorkoutStructure, SimpleStep, RepeatStep

def test_simple_intervals_parses():
    data = {
        "kind": "intervals",
        "total_distance_km": 9.0,
        "estimated_duration_s": 2700,
        "steps": [
            {"type": "warmup", "distance_m": 2500, "target": {"kind": "hr_zone", "zone": "Z2"}},
            {"type": "interval_set", "reps": 6, "children": [
                {"type": "active", "distance_m": 1000, "target": {"kind": "pace", "value": "4:18"}},
                {"type": "recovery", "duration_s": 120, "target": {"kind": "effort", "label": "souple"}},
            ]},
            {"type": "cooldown", "distance_m": 2000, "target": {"kind": "hr_zone", "zone": "Z2"}},
        ],
    }
    w = WorkoutStructure.model_validate(data)
    assert w.kind == "intervals"
    assert len(w.steps) == 3
    assert isinstance(w.steps[1], RepeatStep)
    assert w.steps[1].reps == 6

def test_simple_step_requires_xor_distance_duration():
    with pytest.raises(ValidationError):
        SimpleStep.model_validate({"type": "active"})  # neither
    with pytest.raises(ValidationError):
        SimpleStep.model_validate({"type": "active", "distance_m": 100, "duration_s": 60})  # both

def test_long_run_with_progression():
    data = {
        "kind": "long_run",
        "total_distance_km": 30.0,
        "steps": [
            {"type": "active", "distance_m": 25000, "target": {"kind": "hr_zone", "zone": "Z2"}},
            {"type": "active", "distance_m": 5000, "target": {"kind": "pace_range", "min": "5:10", "max": "5:20"}},
        ],
    }
    w = WorkoutStructure.model_validate(data)
    assert w.total_distance_km == 30.0
    assert w.steps[1].target.kind == "pace_range"

def test_rejects_unknown_kind():
    with pytest.raises(ValidationError):
        WorkoutStructure.model_validate({
            "kind": "yoga",  # invalid
            "total_distance_km": 0,
            "steps": [],
        })
