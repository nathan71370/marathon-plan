from __future__ import annotations

from dataclasses import dataclass

from app.db import connect


@dataclass
class WorkoutPush:
    workout_id: int
    garmin_workout_id: str
    scheduled_date: str
    content_hash: str
    pushed_at: str


def _row(r) -> WorkoutPush:
    return WorkoutPush(
        workout_id=r["workout_id"],
        garmin_workout_id=r["garmin_workout_id"],
        scheduled_date=r["scheduled_date"],
        content_hash=r["content_hash"],
        pushed_at=r["pushed_at"],
    )


async def list_all() -> list[WorkoutPush]:
    async with connect() as c:
        rows = await (await c.execute("SELECT * FROM workout_pushes")).fetchall()
    return [_row(r) for r in rows]


async def get_by_workout_id(workout_id: int) -> WorkoutPush | None:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT * FROM workout_pushes WHERE workout_id = ?", (workout_id,)
        )).fetchone()
    return _row(row) if row else None


async def upsert(
    workout_id: int,
    garmin_workout_id: str,
    scheduled_date: str,
    content_hash: str,
) -> None:
    async with connect() as c:
        await c.execute(
            "INSERT INTO workout_pushes "
            "(workout_id, garmin_workout_id, scheduled_date, content_hash) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(workout_id) DO UPDATE SET "
            "  garmin_workout_id = excluded.garmin_workout_id, "
            "  scheduled_date = excluded.scheduled_date, "
            "  content_hash = excluded.content_hash, "
            "  pushed_at = datetime('now')",
            (workout_id, garmin_workout_id, scheduled_date, content_hash),
        )
        await c.commit()


async def delete(workout_id: int) -> None:
    async with connect() as c:
        await c.execute("DELETE FROM workout_pushes WHERE workout_id = ?", (workout_id,))
        await c.commit()


async def delete_all() -> int:
    async with connect() as c:
        cur = await c.execute("DELETE FROM workout_pushes")
        await c.commit()
        return cur.rowcount


async def sync_status() -> dict:
    """Row counts for the UI drift badge.

    Note: `out_of_sync` is ALWAYS zero here — this repo only knows about
    pushed rows. The real drift count (local-only workouts, content_hash
    mismatch, etc.) is computed by the `/api/garmin/sync-status` route
    in Task 7, which joins workouts against pushes.
    """
    async with connect() as c:
        row = await (await c.execute(
            "SELECT COUNT(*) AS n FROM workout_pushes"
        )).fetchone()
        in_sync = row["n"] if row else 0
        last = await (await c.execute(
            "SELECT MAX(pushed_at) AS t FROM workout_pushes"
        )).fetchone()
        last_sync = last["t"] if last and last["t"] else None
    return {"in_sync": in_sync, "out_of_sync": 0, "last_sync_at": last_sync}
