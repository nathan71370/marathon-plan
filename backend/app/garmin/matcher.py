"""Activity ↔ workout matching.

Pure functions. A run is compared with the sessions planned around its day
(the day in the runner's time zone, never the UTC day):

- Same day: it is that day's session unless the distance is wildly off
  (less than 40 % or more than 160 % of the plan). A run cut short still
  belongs to its session; the caller marks it partial.
- Day before / day after: only when the distance is within 20 % of the plan
  (a session moved by a day without telling the app).

`assign` pairs several runs and sessions at once, best pair first, each
session and each run used once: two runs can never claim the same session,
and a session that already has its run is left alone.
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from app.models.activity import Activity
from app.models.domain import Workout
from app.util.dates import local_date_of

WINDOW_DAYS = 1
SAME_DAY_MIN_RATIO = 0.40
SAME_DAY_MAX_RATIO = 1.60
ADJACENT_DAY_TOLERANCE = 0.20
# Under this share of the planned distance the session counts as partly done.
DONE_MIN_RATIO = 0.80


def activity_day(activity: Activity) -> date:
    return activity.local_date or local_date_of(activity.start_time)


def distance_ratio(activity: Activity, workout: Workout) -> float | None:
    """Run distance over planned distance; None when the session has none."""
    if workout.distance_km is None or workout.distance_km <= 0:
        return None
    return activity.distance_m / (workout.distance_km * 1000.0)


def pair_score(activity: Activity, workout: Workout) -> float | None:
    """How far the run is from the session (lower is better); None = no match.

    A same-day pair always beats an adjacent-day one.
    """
    if workout.kind == "rest":
        return None
    ratio = distance_ratio(activity, workout)
    if ratio is None:
        return None
    delta_days = abs((workout.date - activity_day(activity)).days)
    if delta_days > WINDOW_DAYS:
        return None
    gap = abs(ratio - 1.0)
    if delta_days == 0:
        if ratio < SAME_DAY_MIN_RATIO or ratio > SAME_DAY_MAX_RATIO:
            return None
        return gap
    if gap > ADJACENT_DAY_TOLERANCE:
        return None
    return 1.0 + gap


def assign(
    activities: Iterable[Activity],
    workouts: Iterable[Workout],
    *,
    taken_workout_ids: Iterable[int] = (),
) -> dict[str, int]:
    """Pair runs with sessions, one to one. Returns `{activity_id: workout_id}`.

    Deterministic: best score first, then the earliest run, then the lowest ids.
    """
    taken = set(taken_workout_ids)
    free = [w for w in workouts if w.id not in taken]
    pairs: list[tuple[float, str, str, int]] = []
    for a in activities:
        for w in free:
            score = pair_score(a, w)
            if score is not None:
                pairs.append((score, a.start_time.isoformat(), a.id, w.id))
    pairs.sort()
    result: dict[str, int] = {}
    used: set[int] = set()
    for _score, _start, activity_id, workout_id in pairs:
        if activity_id in result or workout_id in used:
            continue
        result[activity_id] = workout_id
        used.add(workout_id)
    return result


def match_workout(activity: Activity, candidates: Iterable[Workout]) -> int | None:
    """The session of a single run, or None."""
    return assign([activity], candidates).get(activity.id)


def status_for(activity: Activity, workout: Workout) -> str:
    """`done`, or `partial` when the run was clearly shorter than planned."""
    ratio = distance_ratio(activity, workout)
    if ratio is not None and ratio < DONE_MIN_RATIO:
        return "partial"
    return "done"
