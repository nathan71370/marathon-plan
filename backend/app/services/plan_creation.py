"""Turning a generated plan into the stored one, and the values the
creation form starts from."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, timedelta

from app.db import connect
from app.garmin import reconcile as reconcile_service
from app.logging_conf import log
from app.repositories import plans as plans_repo


def time_text(seconds: int | None) -> str:
    if not seconds:
        return ""
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


async def defaults(today: date) -> dict:
    """What is already known about the runner: the current plan's heart rate
    and VMA, and the habits their recent runs show."""
    plan = await plans_repo.get_plan()
    since = (today - timedelta(days=today.weekday() + 42)).isoformat()  # six full weeks
    this_monday = (today - timedelta(days=today.weekday())).isoformat()
    async with connect() as c:
        rows = await (await c.execute(
            "SELECT local_date, distance_m FROM activities "
            "WHERE local_date >= ? AND local_date < ?",
            (since, this_monday),
        )).fetchall()

    weekly_km = run_days = long_run_day = None
    if rows:
        per_week: dict[date, float] = defaultdict(float)
        per_day: dict[int, list[float]] = defaultdict(list)
        for r in rows:
            day = date.fromisoformat(r["local_date"])
            per_week[day - timedelta(days=day.weekday())] += r["distance_m"] / 1000
            per_day[day.isoweekday()].append(r["distance_m"] / 1000)
        # the four fullest of the six weeks: a week off does not lower the figure
        best = sorted(per_week.values(), reverse=True)[:4]
        weekly_km = round(sum(best) / len(best))
        usual = sorted(d for d, runs in per_day.items() if len(runs) >= 2)
        if 3 <= len(usual) <= 6:
            run_days = usual
            long_run_day = max(usual, key=lambda d: sum(per_day[d]) / len(per_day[d]))
    return {
        "has_plan": plan is not None,
        "hr_max": plan.hr_max if plan else None,
        "vma_kmh": plan.vma_kmh if plan else None,
        "weekly_km": weekly_km,
        "run_days": run_days,
        "long_run_day": long_run_day,
    }


async def _remove_from_watch() -> None:
    """Sessions of the old plan already sent to Garmin are taken back when
    the account is reachable. Never blocks the creation."""
    async with connect() as c:
        pushed = (await (await c.execute("SELECT COUNT(*) FROM workout_pushes")).fetchone())[0]
    if not pushed:
        return
    try:
        from app.garmin import sync as sync_service
        await sync_service.unsync_all()
    except Exception as e:  # not signed in, Garmin down…
        log.info("plan.create.unsync_skipped", error=str(e))


async def save(draft: dict, *, replace: bool) -> dict | None:
    """Store the plan. Returns `None` when one exists and `replace` is false.
    Replacing drops the old weeks and sessions; the runs already imported
    stay and are matched again against the new sessions."""
    existing = await plans_repo.get_plan()
    if existing and not replace:
        return None
    if existing:
        await _remove_from_watch()

    count = 0
    async with connect() as c:
        await c.execute("DELETE FROM plans")  # weeks, sessions and pushes follow
        await c.execute("DELETE FROM plan_proposals")
        await c.execute(
            "UPDATE activities SET workout_id = NULL, match_source = NULL, verdict_json = NULL"
        )
        await c.execute(
            "INSERT INTO plans (id, name, race_date, race_name, goal_time, target_pace, "
            "vma_kmh, hr_max, zones_json) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                draft["race_name"], draft["race_date"], draft["race_name"],
                time_text(draft["goal_time_s"]), draft["target_pace"],
                draft["vma_kmh"], draft["hr_max"], json.dumps(draft["zones"]),
            ),
        )
        for week in draft["weeks"]:
            cur = await c.execute(
                "INSERT INTO weeks (plan_id, number, start_date, end_date, phase, planned_km, notes) "
                "VALUES (1, ?, ?, ?, ?, ?, ?)",
                (week["number"], week["start_date"], week["end_date"], week["phase"],
                 week["planned_km"], week["notes"]),
            )
            for w in week["workouts"]:
                await c.execute(
                    "INSERT INTO workouts (week_id, day_of_week, date, original_date, kind, "
                    "distance_km, description, structure_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (cur.lastrowid, w["day_of_week"], w["date"], w["date"], w["kind"],
                     w["distance_km"], w["description"],
                     json.dumps(w["structure"]) if w["structure"] else None),
                )
                count += 1
        await c.commit()

    matched = (await reconcile_service.reconcile())["matched"]
    log.info("plan.created", weeks=len(draft["weeks"]), workouts=count, matched=matched)
    return {"ok": True, "weeks": len(draft["weeks"]), "workouts": count}
