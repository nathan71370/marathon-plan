"""Convert our WorkoutStructure → Garmin Connect workout JSON payload.

Schema reference: Garmin's /workout-service/workout POST accepts a
GarminWorkoutDTO. We build the minimal subset needed for running workouts
with pace, HR-range and HR-zone targets.
"""
from __future__ import annotations

import hashlib
from typing import Any

from app.models.domain import Plan, Week, Workout
from app.models.workout_structure import (
    EffortTarget,
    HrRangeTarget,
    HrZoneTarget,
    PaceRangeTarget,
    PaceTarget,
    RepeatStep,
    SimpleStep,
    Target,
)

_STEP_TYPE_MAP = {
    "warmup": {"stepTypeId": 1, "stepTypeKey": "warmup"},
    "active": {"stepTypeId": 3, "stepTypeKey": "interval"},
    "recovery": {"stepTypeId": 4, "stepTypeKey": "recovery"},
    "cooldown": {"stepTypeId": 2, "stepTypeKey": "cooldown"},
}

_NO_TARGET = {"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target"}
_PACE_TARGET = {"workoutTargetTypeId": 6, "workoutTargetTypeKey": "pace.zone"}
_HR_TARGET = {"workoutTargetTypeId": 4, "workoutTargetTypeKey": "heart.rate.zone"}


def _pace_to_ms(pace: str) -> float:
    """Convert "M:SS" per-km pace string to m/s."""
    m, s = pace.split(":")
    sec_per_km = int(m) * 60 + int(s)
    return 1000.0 / sec_per_km


def _end_condition(step: SimpleStep) -> dict[str, Any]:
    if step.distance_m is not None:
        return {
            "endCondition": {"conditionTypeId": 3, "conditionTypeKey": "distance"},
            "endConditionValue": float(step.distance_m),  # Garmin expects meters
        }
    return {
        "endCondition": {"conditionTypeId": 2, "conditionTypeKey": "time"},
        "endConditionValue": float(step.duration_s or 0),
    }


def _zone_bpm(zone: str, plan: Plan) -> tuple[int, int]:
    entry = (plan.zones_json or {}).get(zone, {})
    bpm = entry.get("bpm")
    if isinstance(bpm, (list, tuple)) and len(bpm) == 2:
        return int(bpm[0]), int(bpm[1])
    # percent fallback, same as fit_builder
    pct = {
        "Z1": (0.50, 0.60),
        "Z2": (0.60, 0.70),
        "Z3": (0.70, 0.80),
        "Z4": (0.80, 0.90),
        "Z5": (0.90, 1.00),
    }[zone]
    return int(plan.hr_max * pct[0]), int(plan.hr_max * pct[1])


def _target_fields(target: Target | None, plan: Plan) -> dict[str, Any]:
    if target is None or isinstance(target, EffortTarget):
        return {"targetType": _NO_TARGET, "targetValueOne": None, "targetValueTwo": None}
    if isinstance(target, PaceTarget):
        total_s = int(target.value.split(":")[0]) * 60 + int(target.value.split(":")[1])
        lo = 1000.0 / (total_s + 2)
        hi = 1000.0 / max(total_s - 2, 1)
        return {"targetType": _PACE_TARGET, "targetValueOne": lo, "targetValueTwo": hi}
    if isinstance(target, PaceRangeTarget):
        return {
            "targetType": _PACE_TARGET,
            "targetValueOne": _pace_to_ms(target.max),  # slower = lower m/s
            "targetValueTwo": _pace_to_ms(target.min),  # faster = higher m/s
        }
    if isinstance(target, HrRangeTarget):
        return {
            "targetType": _HR_TARGET,
            "targetValueOne": target.min,
            "targetValueTwo": target.max,
        }
    if isinstance(target, HrZoneTarget):
        lo, hi = _zone_bpm(target.zone, plan)
        return {"targetType": _HR_TARGET, "targetValueOne": lo, "targetValueTwo": hi}
    return {"targetType": _NO_TARGET, "targetValueOne": None, "targetValueTwo": None}


def _simple_step_dto(step: SimpleStep, plan: Plan, step_order: int) -> dict[str, Any]:
    return {
        "type": "ExecutableStepDTO",
        "stepOrder": step_order,
        "stepType": _STEP_TYPE_MAP[step.type],
        "description": step.note,
        **_end_condition(step),
        **_target_fields(step.target, plan),
    }


def _repeat_group_dto(step: RepeatStep, plan: Plan, step_order: int) -> dict[str, Any]:
    children = [_simple_step_dto(c, plan, i + 1) for i, c in enumerate(step.children)]
    return {
        "type": "RepeatGroupDTO",
        "stepOrder": step_order,
        "stepType": {"stepTypeId": 6, "stepTypeKey": "repeat"},
        "numberOfIterations": step.reps,
        "workoutSteps": children,
    }


def _workout_name(week: Week, workout: Workout) -> str:
    kind = workout.kind.replace("_", " ").title()
    km = f"{workout.distance_km:g}km" if workout.distance_km else "0km"
    return f"S{week.number:02d} {kind} · {km}"


def build_payload(plan: Plan, week: Week, workout: Workout) -> dict[str, Any]:
    """Build the GarminWorkoutDTO JSON payload for POST /workout-service/workout."""
    if workout.structure is None:
        raise ValueError(f"workout {workout.id} has no structure")

    steps_dto: list[dict[str, Any]] = []
    for i, step in enumerate(workout.structure.steps):
        if isinstance(step, RepeatStep):
            steps_dto.append(_repeat_group_dto(step, plan, i + 1))
        else:
            steps_dto.append(_simple_step_dto(step, plan, i + 1))

    return {
        "workoutName": _workout_name(week, workout),
        "description": workout.description,
        "sportType": {"sportTypeId": 1, "sportTypeKey": "running"},
        "workoutSegments": [
            {
                "segmentOrder": 1,
                "sportType": {"sportTypeId": 1, "sportTypeKey": "running"},
                "workoutSteps": steps_dto,
            }
        ],
    }


def content_hash(workout: Workout) -> str:
    """Stable hash over structure + scheduled date.

    Drives the diff: any change triggers delete+recreate on Garmin.
    """
    struct_json = (
        workout.structure.model_dump_json(exclude_none=True) if workout.structure else ""
    )
    payload = f"{struct_json}|{workout.date.isoformat()}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()
