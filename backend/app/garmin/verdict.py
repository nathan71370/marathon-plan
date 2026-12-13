"""Rules-based post-run verdict (spec §6.7).

No LLM. Four signals — pace, avg HR vs target zone, cardiac drift, cadence.
Severity is `max` across signals; label maps 0→propre, 1→à surveiller,
2→notable.

Current scope limit: the extractors look only at the FIRST matching active
step. Workouts with heterogeneous pace targets across blocks (e.g. tempo
block + sprint block) will be evaluated against the first block only.
Per-block verdicts would require splitting the activity's splits into
windows — reserved for phase 5.
"""
from __future__ import annotations

from collections.abc import Iterator

from app.models.activity import Activity, Verdict
from app.models.domain import Workout
from app.models.workout_structure import SimpleStep, Step, WorkoutStructure

# Thresholds -----------------------------------------------------------------
DRIFT_WARN = 0.08    # >= this → severity 2
DRIFT_OK = 0.05      # < this → emit "contained" message
CADENCE_LOW = 165    # spm; < this → severity 1

# Pace tolerances are asymmetric on purpose: running faster than the plan is
# more often a discipline bug (paying for it on the next long run), running
# slower has legitimate reasons (fatigue / weather / uphill) and deserves a
# wider grace band.
PACE_FAST_TOLERANCE_S = 10
PACE_SLOW_TOLERANCE_S = 15

# Verdict messages — module constants so tests can assert identity rather
# than substring, and the UI layer (/bilans) can swap copy without touching
# logic.
MSG_PACE_FAST = "Sortie plus rapide que la cible — retiens-toi sur les prochains LR."
MSG_PACE_SLOW = "Plus lent que prévu — fatigue ? météo ?"
MSG_PACE_ON_TARGET = "Pace dans la cible."
MSG_HR_OVER_ZONE = "FC moyenne au-dessus de {zone}."
MSG_DRIFT_HIGH = "Dérive cardiaque élevée — fatigue ou déshydratation probable."
MSG_DRIFT_OK = "Dérive cardiaque contenue."
MSG_CADENCE_LOW = "Cadence basse — surveille ta foulée."

_LABELS = ["propre", "à surveiller", "notable"]


def _parse_pace(s: str) -> int:
    """'4:18' or '4:18/km' → seconds per km.

    Raises `ValueError` on malformed input. We surface rather than swallow
    because a malformed pace string indicates bad plan data — silently
    skipping the pace check would hide the problem downstream.
    """
    s = s.strip().replace("/km", "").strip()
    if ":" not in s:
        return int(float(s))
    m, sec = s.split(":")
    return int(m) * 60 + int(sec)


def _iter_simple_steps(structure: WorkoutStructure) -> Iterator[SimpleStep]:
    """Flatten interval_set children so we only yield SimpleSteps."""
    for step in structure.steps:
        if step.type == "interval_set":
            yield from step.children
        else:
            yield step  # type: ignore[misc]  # narrowed by the type check above


def _flattened_active_steps(structure: WorkoutStructure) -> list[SimpleStep]:
    """Every active SimpleStep in the workout, including those nested inside
    interval_set RepeatSteps."""
    return [s for s in _iter_simple_steps(structure) if s.type == "active"]


def extract_target_pace_range(workout: Workout) -> tuple[int, int] | None:
    """Return `(min_s_per_km, max_s_per_km)` from the first active step with a
    pace-like target.

    - `pace` target → widened by ±2 s/km to match the Garmin-side range we
      push for single pace targets in Phase 3.
    - `pace_range` target → returned as-is.
    - Other target kinds (hr_zone, hr_range, effort) → skipped.

    Note: only the FIRST matching step is returned. Workouts with multiple
    pace-targeted blocks are evaluated against the first block only.
    """
    structure = workout.structure
    if structure is None:
        return None
    for step in _flattened_active_steps(structure):
        t = step.target
        if t is None:
            continue
        if t.kind == "pace":
            v = _parse_pace(t.value)
            return (v - 2, v + 2)
        if t.kind == "pace_range":
            return (_parse_pace(t.min), _parse_pace(t.max))
    return None


def extract_target_zone(workout: Workout) -> str | None:
    """Return the `Z1..Z5` of the first active step with an `hr_zone` target."""
    structure = workout.structure
    if structure is None:
        return None
    for step in _flattened_active_steps(structure):
        t = step.target
        if t is None:
            continue
        if t.kind == "hr_zone":
            return t.zone
    return None


def compute_verdict(
    activity: Activity, workout: Workout, zones: dict[str, dict]
) -> Verdict:
    """Compute a rules-based verdict from the 4 signals (spec §6.7)."""
    messages: list[str] = []
    severity = 0

    # ── pace ────────────────────────────────────────────────────────────
    pace_range = extract_target_pace_range(workout)
    if pace_range is not None:
        pmin, pmax = pace_range
        if activity.avg_pace_s_per_km < pmin - PACE_FAST_TOLERANCE_S:
            messages.append(MSG_PACE_FAST)
            severity = max(severity, 1)
        elif activity.avg_pace_s_per_km > pmax + PACE_SLOW_TOLERANCE_S:
            messages.append(MSG_PACE_SLOW)
            severity = max(severity, 1)
        else:
            messages.append(MSG_PACE_ON_TARGET)

    # ── HR zone ─────────────────────────────────────────────────────────
    zone = extract_target_zone(workout)
    if zone and activity.avg_hr is not None:
        zone_def = zones.get(zone) or {}
        bpm = zone_def.get("bpm") or [0, 999]
        if activity.avg_hr > bpm[1]:
            messages.append(MSG_HR_OVER_ZONE.format(zone=zone))
            severity = max(severity, 1)

    # ── drift ───────────────────────────────────────────────────────────
    if activity.hr_drift_pct is not None:
        if activity.hr_drift_pct >= DRIFT_WARN:
            messages.append(MSG_DRIFT_HIGH)
            severity = max(severity, 2)
        elif activity.hr_drift_pct < DRIFT_OK:
            messages.append(MSG_DRIFT_OK)

    # ── cadence ─────────────────────────────────────────────────────────
    if activity.avg_cadence_spm is not None and activity.avg_cadence_spm < CADENCE_LOW:
        messages.append(MSG_CADENCE_LOW)
        severity = max(severity, 1)

    return Verdict(verdict=_LABELS[severity], severity=severity, messages=messages)
