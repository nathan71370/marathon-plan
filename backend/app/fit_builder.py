"""Build a Garmin FIT workout file from a Plan + Workout.

Requires fit-tool 0.9.x (tested with 0.9.15).
"""
from __future__ import annotations

from fit_tool.fit_file_builder import FitFileBuilder
from fit_tool.profile.messages.file_id_message import FileIdMessage
from fit_tool.profile.messages.workout_message import WorkoutMessage
from fit_tool.profile.messages.workout_step_message import WorkoutStepMessage
from fit_tool.profile.profile_type import (
    FileType,
    Intensity,
    Sport,
    SubSport,
    WorkoutStepDuration,
    WorkoutStepTarget,
)

from app.models.domain import Plan, Workout
from app.models.workout_structure import (
    HrRangeTarget,
    HrZoneTarget,
    PaceRangeTarget,
    PaceTarget,
    RepeatStep,
    SimpleStep,
)

# ---------------------------------------------------------------------------
# Intensity mapping
# ---------------------------------------------------------------------------

_INTENSITY_MAP: dict[str, Intensity] = {
    "warmup": Intensity.WARMUP,
    "active": Intensity.ACTIVE,
    "recovery": Intensity.RECOVERY,
    "cooldown": Intensity.COOLDOWN,
}


# ---------------------------------------------------------------------------
# Pace helpers
# ---------------------------------------------------------------------------

def _pace_str_to_ms(pace: str) -> float:
    """Convert 'M:SS' pace/km string to m/s."""
    parts = pace.split(":")
    minutes = int(parts[0])
    seconds = int(parts[1])
    seconds_per_km = minutes * 60 + seconds
    return 1000.0 / seconds_per_km


# ---------------------------------------------------------------------------
# HR zone → bpm range helper
# ---------------------------------------------------------------------------

# Default HR zones as percentages of hr_max (Garmin standard zones).
# Used only when plan.zones_json doesn't have bpm data for the zone.
_ZONE_PCT: dict[str, tuple[float, float]] = {
    "Z1": (0.50, 0.60),
    "Z2": (0.60, 0.70),
    "Z3": (0.70, 0.80),
    "Z4": (0.80, 0.90),
    "Z5": (0.90, 1.00),
}


def _zone_to_bpm(zone: str, plan: Plan) -> tuple[int, int]:
    """Resolve a zone label to a (min_bpm, max_bpm) pair."""
    zones_data = plan.zones_json or {}
    entry = zones_data.get(zone)
    if entry and isinstance(entry.get("bpm"), (list, tuple)) and len(entry["bpm"]) == 2:
        lo, hi = entry["bpm"]
        return int(lo), int(hi)
    # Fallback: percentage of hr_max
    lo_pct, hi_pct = _ZONE_PCT.get(zone, (0.60, 0.70))
    return int(plan.hr_max * lo_pct), int(plan.hr_max * hi_pct)


# ---------------------------------------------------------------------------
# Step builders
# ---------------------------------------------------------------------------

def _build_step(
    step: SimpleStep,
    plan: Plan,
    step_index: int,
) -> WorkoutStepMessage:
    msg = WorkoutStepMessage()
    msg.message_index = step_index
    msg.workout_step_name = step.type[:16]
    msg.intensity = _INTENSITY_MAP.get(step.type, Intensity.ACTIVE)

    # Duration
    if step.distance_m is not None:
        msg.duration_type = WorkoutStepDuration.DISTANCE
        # FIT stores distance in cm
        msg.duration_distance = float(step.distance_m * 100)
    else:
        msg.duration_type = WorkoutStepDuration.TIME
        # FIT stores time in ms
        msg.duration_time = float((step.duration_s or 0) * 1000)

    # Target
    target = step.target
    if target is None:
        msg.target_type = WorkoutStepTarget.OPEN
    elif isinstance(target, PaceTarget):
        # ±2 sec/km tolerance around nominal pace
        # at X sec/km: speed_hi = 1000/(T-2), speed_lo = 1000/(T+2)
        total_s = int(target.value.split(":")[0]) * 60 + int(target.value.split(":")[1])
        speed_hi = 1000.0 / max(total_s - 2, 1)
        speed_lo = 1000.0 / (total_s + 2)
        msg.target_type = WorkoutStepTarget.SPEED
        # fit-tool stores custom speed in mm/s (1000 * m/s), encoded as uint32
        msg.custom_target_speed_high = speed_hi
        msg.custom_target_speed_low = speed_lo
    elif isinstance(target, PaceRangeTarget):
        speed_hi = _pace_str_to_ms(target.min)  # faster pace → higher m/s
        speed_lo = _pace_str_to_ms(target.max)  # slower pace → lower m/s
        msg.target_type = WorkoutStepTarget.SPEED
        msg.custom_target_speed_high = speed_hi
        msg.custom_target_speed_low = speed_lo
    elif isinstance(target, HrRangeTarget):
        msg.target_type = WorkoutStepTarget.HEART_RATE
        # fit-tool encodes HR targets as bpm + 100 offset
        msg.custom_target_heart_rate_high = target.max + 100
        msg.custom_target_heart_rate_low = target.min + 100
    elif isinstance(target, HrZoneTarget):
        lo, hi = _zone_to_bpm(target.zone, plan)
        msg.target_type = WorkoutStepTarget.HEART_RATE
        msg.custom_target_heart_rate_high = hi + 100
        msg.custom_target_heart_rate_low = lo + 100
    else:
        msg.target_type = WorkoutStepTarget.OPEN

    return msg


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def build_fit_file(plan: Plan, workout: Workout) -> bytes:
    """Build a Garmin FIT workout file and return raw bytes.

    Args:
        plan:    The training plan (used for HR zones and metadata).
        workout: The specific workout; must not be kind='rest'.

    Returns:
        Raw FIT bytes (magic '.FIT' at offset 8).

    Raises:
        ValueError: If workout.kind == 'rest'.
    """
    if workout.kind == "rest":
        raise ValueError("Cannot build FIT file for a rest workout")

    # Workout name — truncated to 15 chars per Garmin display limit
    raw_name = f"S{workout.id:02d} {workout.kind}"
    workout_name = raw_name[:15]

    # Flatten steps (expand RepeatStep)
    flat_steps: list[SimpleStep] = []
    if workout.structure and workout.structure.steps:
        for step in workout.structure.steps:
            if isinstance(step, RepeatStep):
                for _ in range(step.reps):
                    flat_steps.extend(step.children)
            else:
                flat_steps.append(step)

    # Build FIT messages
    builder = FitFileBuilder()

    # File ID
    file_id = FileIdMessage()
    file_id.type = FileType.WORKOUT
    builder.add(file_id)

    # Workout header
    wkt = WorkoutMessage()
    wkt.sport = Sport.RUNNING
    wkt.sub_sport = SubSport.GENERIC
    wkt.workout_name = workout_name
    wkt.num_valid_steps = len(flat_steps)
    builder.add(wkt)

    # Workout steps
    for idx, simple_step in enumerate(flat_steps):
        step_msg = _build_step(simple_step, plan, idx)
        builder.add(step_msg)

    fit_file = builder.build()
    return fit_file.to_bytes()
