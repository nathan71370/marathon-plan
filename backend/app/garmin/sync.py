"""Sync service: compute diff against workout_pushes, apply via adapter, emit SSE events.

Public API:
    - run_sync(on_event, sleep_between=0.6) → SyncSummary (dict).
      Computes create/update/delete, applies in order, emits progress events.
    - push_single(workout_id) → garmin_workout_id.
    - unsync_all() → deleted_count.

Concurrency: module-level asyncio.Lock ensures only one sync at a time.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, TypedDict

import structlog

from app.db import connect
from app.garmin import adapter as garmin_adapter
from app.garmin.workout_builder import build_payload, content_hash
from app.models.domain import Week, Workout
from app.repositories import plans as plans_repo
from app.repositories import pushes as pushes_repo
from app.repositories import workouts as workouts_repo
from app.repositories.workouts import row_to_workout

log = structlog.get_logger()
_sync_lock = asyncio.Lock()


class SyncSummary(TypedDict):
    created: int
    updated: int
    deleted: int
    skipped: int


class SyncInProgressError(RuntimeError):
    """Raised when run_sync is called while another sync is in progress."""


EventCallback = (
    Callable[[dict[str, Any]], None]
    | Callable[[dict[str, Any]], Awaitable[None]]
)


async def _emit(cb: EventCallback, event: dict) -> None:
    r = cb(event)
    if asyncio.iscoroutine(r):
        await r


async def _load_context() -> tuple[dict[int, Week], list[Workout]]:
    """Load all weeks (keyed by id) and all pushable workouts.

    "Pushable" = kind != 'rest' AND structure_json IS NOT NULL. The race-day
    row (kind='race') has no structure and is excluded — we don't push the
    marathon itself as a workout template; it lives in the user's calendar.
    """
    async with connect() as c:
        week_rows = await (await c.execute("SELECT * FROM weeks")).fetchall()
        workout_rows = await (await c.execute(
            "SELECT * FROM workouts "
            "WHERE kind != 'rest' AND structure_json IS NOT NULL "
            "ORDER BY date"
        )).fetchall()
    weeks = {r["id"]: Week(**{k: r[k] for k in r.keys()}) for r in week_rows}  # noqa: SIM118
    workouts = [row_to_workout(r) for r in workout_rows]
    return weeks, workouts


async def run_sync(
    on_event: EventCallback,
    sleep_between: float = 0.6,
) -> SyncSummary:
    """Entry point — compute diff, apply, emit progress events."""
    if _sync_lock.locked():
        raise SyncInProgressError("A sync is already running")

    async with _sync_lock:
        adapter = await garmin_adapter.get_adapter()
        plan = await plans_repo.get_plan()
        if plan is None:
            raise RuntimeError("No plan seeded; cannot sync")

        weeks, workouts = await _load_context()
        pushes = await pushes_repo.list_all()
        pushes_by_id = {p.workout_id: p for p in pushes}

        to_create: list[Workout] = []
        to_update: list[tuple[Workout, pushes_repo.WorkoutPush]] = []
        skipped = 0

        for w in workouts:
            new_hash = content_hash(w)
            existing = pushes_by_id.get(w.id)
            if existing is None:
                to_create.append(w)
            elif (
                existing.content_hash != new_hash
                or existing.scheduled_date != w.date.isoformat()
            ):
                to_update.append((w, existing))
            else:
                skipped += 1

        # Deletes: pushes whose workout no longer exists OR is now rest
        live_ids = {w.id for w in workouts}
        to_delete: list[pushes_repo.WorkoutPush] = [
            p for p in pushes if p.workout_id not in live_ids
        ]

        total = len(to_create) + len(to_update) + len(to_delete)
        done = 0
        summary: SyncSummary = {
            "created": 0, "updated": 0, "deleted": 0, "skipped": skipped,
        }

        async def _step(label: str) -> None:
            nonlocal done
            done += 1
            await _emit(on_event, {
                "type": "progress", "done": done, "total": total,
                "current_label": label,
            })
            if sleep_between:
                await asyncio.sleep(sleep_between)

        # Apply creates
        for w in to_create:
            week = weeks[w.week_id]
            payload = build_payload(plan, week, w)
            garmin_id = await asyncio.to_thread(adapter.create_workout, payload)
            await asyncio.to_thread(
                adapter.schedule_workout, garmin_id, w.date.isoformat()
            )
            await pushes_repo.upsert(
                w.id, garmin_id, w.date.isoformat(), content_hash(w)
            )
            summary["created"] += 1
            await _step(f"Create · S{week.number:02d} {w.kind}")

        # Apply updates (delete old + recreate)
        for w, existing in to_update:
            week = weeks[w.week_id]
            await asyncio.to_thread(adapter.delete_workout, existing.garmin_workout_id)
            payload = build_payload(plan, week, w)
            garmin_id = await asyncio.to_thread(adapter.create_workout, payload)
            await asyncio.to_thread(
                adapter.schedule_workout, garmin_id, w.date.isoformat()
            )
            await pushes_repo.upsert(
                w.id, garmin_id, w.date.isoformat(), content_hash(w)
            )
            summary["updated"] += 1
            await _step(f"Update · S{week.number:02d} {w.kind}")

        # Apply deletes
        for push in to_delete:
            await asyncio.to_thread(adapter.delete_workout, push.garmin_workout_id)
            await pushes_repo.delete(push.workout_id)
            summary["deleted"] += 1
            await _step(f"Delete · workout #{push.workout_id}")

        await _emit(on_event, {"type": "done", "summary": summary})
        log.info("garmin.sync.done", **summary)
        return summary


async def push_single(workout_id: int) -> str:
    """Push or re-push one workout. Returns the garmin_workout_id."""
    w = await workouts_repo.get_by_id(workout_id)
    if w is None:
        raise ValueError(f"workout {workout_id} not found")
    if w.kind == "rest":
        raise ValueError("cannot push a rest workout")
    if w.structure is None:
        raise ValueError("cannot push a workout with no structure (e.g. race day)")

    adapter = await garmin_adapter.get_adapter()
    plan = await plans_repo.get_plan()
    if plan is None:
        raise RuntimeError("No plan seeded")

    # Fetch the week for proper name formatting
    async with connect() as c:
        row = await (await c.execute(
            "SELECT * FROM weeks WHERE id = ?", (w.week_id,)
        )).fetchone()
    if row is None:
        raise RuntimeError(f"week {w.week_id} not found for workout {workout_id}")
    week = Week(**{k: row[k] for k in row.keys()})  # noqa: SIM118

    existing = await pushes_repo.get_by_workout_id(workout_id)
    if existing is not None:
        await asyncio.to_thread(adapter.delete_workout, existing.garmin_workout_id)

    payload = build_payload(plan, week, w)
    garmin_id = await asyncio.to_thread(adapter.create_workout, payload)
    await asyncio.to_thread(adapter.schedule_workout, garmin_id, w.date.isoformat())
    await pushes_repo.upsert(
        workout_id, garmin_id, w.date.isoformat(), content_hash(w)
    )
    return garmin_id


async def unsync_all() -> int:
    """Delete every push on Garmin + clear the table. Returns count deleted."""
    adapter = await garmin_adapter.get_adapter()
    pushes = await pushes_repo.list_all()
    for p in pushes:
        try:
            await asyncio.to_thread(adapter.delete_workout, p.garmin_workout_id)
        except Exception as e:
            log.warning(
                "garmin.unsync.delete_failed",
                workout_id=p.workout_id, error=str(e),
            )
    return await pushes_repo.delete_all()
