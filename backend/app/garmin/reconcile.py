"""Linking Garmin activities to planned sessions, and keeping both sides in step.

Every link goes through `link` / `unlink`, whoever asks (the pull, the manual
match endpoints, the recalculation): the verdict is recomputed for the session
really linked and the session's status follows.

Rules:
- A choice made by hand (`match_source = 'manual'`, linked or not) is never
  changed by the automatic matching.
- A session has at most one activity. Linking a second one by hand frees the
  first.
- Unlinking gives the session back its `planned` status when nothing else
  justifies `done` / `partial`.
"""
from __future__ import annotations

import json
from datetime import timedelta

import structlog

from app.db import connect
from app.garmin.matcher import activity_day, assign, status_for
from app.garmin.verdict import compute_verdict
from app.models.activity import Activity
from app.models.domain import Workout
from app.repositories import activities as acts_repo
from app.repositories import workouts as workouts_repo
from app.repositories.workouts import row_to_workout

log = structlog.get_logger()


async def load_zones() -> dict[str, dict]:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT zones_json FROM plans ORDER BY id LIMIT 1"
        )).fetchone()
    if not row or not row[0]:
        return {}
    try:
        return json.loads(row[0])
    except json.JSONDecodeError:
        return {}


async def link(
    activity: Activity, workout: Workout, *, source: str, zones: dict | None = None
) -> None:
    """Attach `activity` to `workout`: verdict, link, session status."""
    if zones is None:
        zones = await load_zones()
    verdict = compute_verdict(activity, workout, zones)
    async with connect() as c:
        await c.execute(
            "UPDATE activities SET workout_id = ?, match_source = ?, verdict_json = ? "
            "WHERE id = ?",
            (workout.id, source, verdict.model_dump_json(), activity.id),
        )
        # A status the runner set (skipped, partial, done) is kept.
        await c.execute(
            "UPDATE workouts SET status = ?, modified_at = datetime('now') "
            "WHERE id = ? AND status = 'planned'",
            (status_for(activity, workout), workout.id),
        )
        await c.commit()


async def unlink(activity_id: str, *, source: str | None) -> None:
    """Detach an activity. `source='manual'` keeps the automatic matching away
    from it; `None` lets it be matched again."""
    async with connect() as c:
        row = await (await c.execute(
            "SELECT workout_id FROM activities WHERE id = ?", (activity_id,)
        )).fetchone()
        if row is None:
            return
        workout_id = row["workout_id"]
        await c.execute(
            "UPDATE activities SET workout_id = NULL, match_source = ?, verdict_json = NULL "
            "WHERE id = ?",
            (source, activity_id),
        )
        if workout_id is not None:
            other = await (await c.execute(
                "SELECT 1 FROM activities WHERE workout_id = ? LIMIT 1", (workout_id,)
            )).fetchone()
            if other is None:
                await c.execute(
                    "UPDATE workouts SET status = 'planned', modified_at = datetime('now') "
                    "WHERE id = ? AND status IN ('done', 'partial')",
                    (workout_id,),
                )
        await c.commit()


async def link_manually(activity: Activity, workout: Workout) -> None:
    """The runner says this activity is that session."""
    async with connect() as c:
        rows = await (await c.execute(
            "SELECT id FROM activities WHERE workout_id = ? AND id != ?",
            (workout.id, activity.id),
        )).fetchall()
    for r in rows:
        await unlink(r["id"], source=None)
    if activity.workout_id is not None and activity.workout_id != workout.id:
        await unlink(activity.id, source="manual")
    await link(activity, workout, source="manual")


async def refresh_verdict(workout_id: int) -> None:
    """Recompute the verdict of the activity linked to a session whose content
    changed (recalculated plan)."""
    workout = await workouts_repo.get_by_id(workout_id)
    if workout is None:
        return
    zones = await load_zones()
    for a in await acts_repo.list_by_workout(workout_id):
        verdict = compute_verdict(a, workout, zones)
        async with connect() as c:
            await c.execute(
                "UPDATE activities SET verdict_json = ? WHERE id = ?",
                (verdict.model_dump_json(), a.id),
            )
            await c.commit()


async def reconcile() -> dict[str, int]:
    """Match every activity nobody has decided on yet. Returns
    `{examined, matched}`. Existing links are left as they are."""
    pending = await acts_repo.list_unmatched_auto()
    if not pending:
        return {"examined": 0, "matched": 0}
    days = [activity_day(a) for a in pending]
    first = (min(days) - timedelta(days=1)).isoformat()
    last = (max(days) + timedelta(days=1)).isoformat()
    async with connect() as c:
        rows = await (await c.execute(
            "SELECT * FROM workouts WHERE kind != 'rest' AND date BETWEEN ? AND ? "
            "ORDER BY date, id",
            (first, last),
        )).fetchall()
        taken_rows = await (await c.execute(
            "SELECT DISTINCT workout_id FROM activities WHERE workout_id IS NOT NULL"
        )).fetchall()
    workouts = {r["id"]: row_to_workout(r) for r in rows}
    pairs = assign(
        pending, workouts.values(), taken_workout_ids=[r[0] for r in taken_rows]
    )
    zones = await load_zones()
    by_id = {a.id: a for a in pending}
    for activity_id, workout_id in pairs.items():
        await link(by_id[activity_id], workouts[workout_id], source="auto", zones=zones)
    log.info("reconcile.ok", examined=len(pending), matched=len(pairs))
    return {"examined": len(pending), "matched": len(pairs)}
