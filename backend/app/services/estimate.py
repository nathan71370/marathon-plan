"""Race time the recent key sessions let the runner hope for.

A key session is a run matched with a session that has a pace target
(threshold, race pace, long run with a fast finish). Short repeats are left
out: the heart rate lags behind the effort on them.

For each key session, the laps run above easy effort give a speed and a heart
rate. The heart rate says which share of the runner's VMA that speed was
(same zone model as the plan generator), hence a VMA, hence a race time over
the plan's distance. The estimate of a day is the mean of the last few key
sessions of the six weeks before it.

A tune-up race with a result re-anchors it: a race run flat out says more
than a heart rate. The sessions before the race stop counting, and the race
weighs as much as two sessions.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

from app.db import connect
from app.engine.generator import _race_fraction
from app.repositories import plans as plans_repo

WINDOW_DAYS = 42
MAX_SESSIONS = 4
MIN_EFFORT_S = 600          # ten minutes above easy effort
MIN_LAP_S = 180             # shorter laps: the heart rate has not settled
EFFORT_HR = 0.75            # share of HR max where easy running ends (top of Z2)
SKIPPED_KINDS = ("intervals", "footing_souple", "rest", "tuneup_race")
RACE_WEIGHT = 2
_OFFICIAL_KM = (42.195, 21.0975)

# Share of HR max → share of VMA, through the middle of the plan's zones.
_HR_TO_VMA = [(0.60, 0.62), (0.75, 0.74), (0.85, 0.835), (0.90, 0.925), (1.00, 1.00)]


def vma_share(hr_share: float) -> float:
    points = _HR_TO_VMA
    if hr_share <= points[0][0]:
        return points[0][1]
    for (h0, v0), (h1, v1) in zip(points, points[1:], strict=False):
        if hr_share <= h1:
            return v0 + (v1 - v0) * (hr_share - h0) / (h1 - h0)
    return points[-1][1]


def parse_race_time(text: str | None) -> int | None:
    """'3:45:00', '3h45', '3h45:30', '45:30' → seconds."""
    s = (text or "").strip().lower()
    m = re.match(r"^(\d{1,2})\s*h\s*(\d{1,2})?(?:[:'m\s]+(\d{1,2}))?", s)
    if m:
        total = int(m[1]) * 3600 + int(m[2] or 0) * 60 + int(m[3] or 0)
        return total or None
    m = re.match(r"^(\d{1,3}):(\d{2})(?::(\d{2}))?$", s)
    if not m:
        return None
    a, b = int(m[1]), int(m[2])
    if m[3] is not None:
        total = a * 3600 + b * 60 + int(m[3])
    else:  # "3:45" is hours and minutes, "45:30" minutes and seconds
        total = a * 3600 + b * 60 if a < 10 else a * 60 + b
    return total or None


def parse_pace(text: str | None) -> int | None:
    m = re.search(r"(\d{1,2})[:'](\d{2})", text or "")
    return (int(m[1]) * 60 + int(m[2])) or None if m else None


def official_distance(km: float) -> float:
    return next((d for d in _OFFICIAL_KM if abs(d - km) < 0.06), km)


def has_pace_target(structure: dict | None) -> bool:
    def steps(items):
        for s in items or []:
            if s.get("type") == "interval_set":
                yield from steps(s.get("children"))
            else:
                yield s
    return any(
        (s.get("target") or {}).get("kind") in ("pace", "pace_range")
        for s in steps((structure or {}).get("steps"))
    )


def session_vma(
    splits: list[dict], hr_max: int, *, duration_s: int = 0, distance_m: int = 0,
    avg_hr: int | None = None,
) -> float | None:
    """VMA (km/h) a run points to, or None when it has no sustained effort
    with a heart rate."""
    floor = hr_max * EFFORT_HR
    time_s = dist_km = hr_time = 0.0
    for lap in splits:
        pace, hr = lap.get("pace_s_per_km") or 0, lap.get("avg_hr")
        if pace <= 0 or not hr or hr < floor:
            continue
        # Laps stored before their duration was kept are taken as one kilometre.
        dur = lap.get("duration_s") or pace
        if dur < MIN_LAP_S:
            continue
        time_s += dur
        dist_km += dur / pace
        hr_time += hr * dur
    if not splits and avg_hr and avg_hr >= floor and distance_m > 0:
        time_s, dist_km, hr_time = float(duration_s), distance_m / 1000, float(avg_hr * duration_s)
    if time_s < MIN_EFFORT_S or dist_km <= 0:
        return None
    speed = dist_km / (time_s / 3600)
    vma = speed / vma_share(min(1.0, hr_time / time_s / hr_max))
    return vma if 8 <= vma <= 26 else None


def race_time_s(vma: float, distance_km: float) -> int:
    return round(distance_km / (vma * _race_fraction(distance_km)) * 3600)


def race_vma(distance_km: float, time_s: int) -> float | None:
    """VMA (km/h) a race result points to."""
    if distance_km <= 0 or time_s <= 0:
        return None
    vma = distance_km / (time_s / 3600) / _race_fraction(distance_km)
    return vma if 8 <= vma <= 26 else None


def anchor_on(races: list[tuple[date, float]], day: date) -> tuple[date, float] | None:
    """The last race result of the window before `day`: `(date, vma)`."""
    start = day - timedelta(days=WINDOW_DAYS)
    return max((r for r in races if start < r[0] <= day), key=lambda r: r[0], default=None)


def estimate_on(
    sessions: list[tuple[date, float]], day: date, distance_km: float,
    races: list[tuple[date, float]] | None = None,
) -> tuple[int, int] | None:
    """`(seconds, sessions used)` as of `day`, or None without a key session
    nor a race result in the window. With a race result, only the sessions
    run after it count beside it."""
    start = day - timedelta(days=WINDOW_DAYS)
    anchor = anchor_on(races or [], day)
    if anchor is not None:
        start = anchor[0]
    recent = [v for d, v in sessions if start < d <= day][-MAX_SESSIONS:]
    total, weight = sum(recent), len(recent)
    if anchor is not None:
        total, weight = total + anchor[1] * RACE_WEIGHT, weight + RACE_WEIGHT
    if not weight:
        return None
    return race_time_s(total / weight, distance_km), len(recent)


async def race_estimate(today: date) -> dict:
    plan = await plans_repo.get_plan()
    if plan is None:
        return {"available": False}
    goal_s = parse_race_time(plan.goal_time)
    pace_s = parse_pace(plan.target_pace)

    async with connect() as c:
        race = await (await c.execute(
            "SELECT distance_km FROM workouts WHERE kind = 'race' AND distance_km > 0 "
            "ORDER BY date DESC LIMIT 1"
        )).fetchone()
        week_rows = await (await c.execute(
            "SELECT number, start_date, end_date FROM weeks ORDER BY number"
        )).fetchall()
        placeholders = ",".join("?" * len(SKIPPED_KINDS))
        runs = await (await c.execute(
            f"""
            SELECT COALESCE(a.local_date, substr(a.start_time, 1, 10)) AS day,
                   a.splits_json, a.duration_s, a.distance_m, a.avg_hr, wk.structure_json
            FROM activities a
            JOIN workouts wk ON wk.id = a.workout_id
            WHERE wk.kind NOT IN ({placeholders})
            ORDER BY day ASC, a.start_time ASC
            """,
            SKIPPED_KINDS,
        )).fetchall()

    if race:
        distance_km = official_distance(race["distance_km"])
    elif goal_s and pace_s:
        distance_km = official_distance(round(goal_s / pace_s, 1))
    else:
        return {"available": False}
    if goal_s is None and pace_s:
        goal_s = round(pace_s * distance_km)

    sessions: list[tuple[date, float]] = []
    for r in runs:
        structure = json.loads(r["structure_json"]) if r["structure_json"] else None
        if not has_pace_target(structure):
            continue
        vma = session_vma(
            json.loads(r["splits_json"]) if r["splits_json"] else [], plan.hr_max,
            duration_s=r["duration_s"], distance_m=r["distance_m"], avg_hr=r["avg_hr"],
        )
        if vma is not None:
            sessions.append((date.fromisoformat(r["day"]), vma))

    from app.services import tuneup  # imports this module
    results = [t for t in await tuneup.list_all() if t["result_s"]]
    races: list[tuple[date, float]] = []
    for t in results:
        vma = race_vma(official_distance(t["distance_km"]), t["result_s"])
        if vma is not None:
            races.append((date.fromisoformat(t["date"]), vma))
    anchor = anchor_on(races, today)
    used = next((t for t in results if anchor and t["date"] == anchor[0].isoformat()), None)

    now = estimate_on(sessions, today, distance_km, races)
    before = estimate_on(sessions, today - timedelta(days=7), distance_km, races)
    weeks = []
    for w in week_rows:
        if date.fromisoformat(w["start_date"]) > today:
            break
        at = estimate_on(sessions, min(date.fromisoformat(w["end_date"]), today), distance_km, races)
        weeks.append({"week_number": w["number"], "estimate_s": at[0] if at else None})
    return {
        "available": True,
        "distance_km": distance_km,
        "goal_s": goal_s,
        "estimate_s": now[0] if now else None,
        "sessions": now[1] if now else 0,
        "previous_s": before[0] if before else None,
        "window_days": WINDOW_DAYS,
        # The tune-up race the estimate is anchored on, if any.
        "tuneup": {"date": used["date"], "distance_km": used["distance_km"], "time_s": used["result_s"]}
        if used else None,
        "weeks": weeks,
    }
