# backend/app/repositories/workouts.py
import json
from datetime import date
from app.db import connect
from app.models.domain import Workout
from app.models.workout_structure import WorkoutStructure

def row_to_workout(row) -> Workout:
    raw_struct = row["structure_json"]
    structure = WorkoutStructure.model_validate_json(raw_struct) if raw_struct else None
    return Workout(
        id=row["id"], week_id=row["week_id"], day_of_week=row["day_of_week"],
        date=row["date"], original_date=row["original_date"],
        kind=row["kind"], distance_km=row["distance_km"],
        description=row["description"], structure=structure,
        status=row["status"], modified_at=row["modified_at"],
    )

async def list_by_week(week_id: int) -> list[Workout]:
    async with connect() as c:
        rows = await (await c.execute(
            "SELECT * FROM workouts WHERE week_id = ? ORDER BY day_of_week", (week_id,)
        )).fetchall()
    return [row_to_workout(r) for r in rows]

async def get_by_id(workout_id: int) -> Workout | None:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT * FROM workouts WHERE id = ?", (workout_id,)
        )).fetchone()
    return row_to_workout(row) if row else None

async def get_by_date(d: date) -> Workout | None:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT * FROM workouts WHERE date = ? LIMIT 1", (d.isoformat(),)
        )).fetchone()
    return row_to_workout(row) if row else None

async def get_next_after(d: date) -> Workout | None:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT * FROM workouts WHERE date > ? AND kind != 'rest' "
            "ORDER BY date ASC LIMIT 1", (d.isoformat(),)
        )).fetchone()
    return row_to_workout(row) if row else None

async def update_status(workout_id: int, status: str) -> Workout | None:
    async with connect() as c:
        await c.execute(
            "UPDATE workouts SET status = ?, modified_at = datetime('now') WHERE id = ?",
            (status, workout_id),
        )
        await c.commit()
    return await get_by_id(workout_id)


async def swap_dates(a_id: int, b_id: int) -> tuple[Workout, Workout]:
    async with connect() as c:
        ra = await (await c.execute("SELECT * FROM workouts WHERE id = ?", (a_id,))).fetchone()
        rb = await (await c.execute("SELECT * FROM workouts WHERE id = ?", (b_id,))).fetchone()
        if not ra or not rb:
            raise ValueError("workout not found")
        if ra["week_id"] != rb["week_id"]:
            raise ValueError("can only swap within same week")
        # swap date + day_of_week through an intermediate update (works around UNIQUE(week_id, day_of_week))
        await c.execute("UPDATE workouts SET day_of_week = -1 WHERE id = ?", (a_id,))
        await c.execute(
            "UPDATE workouts SET date = ?, day_of_week = ?, modified_at = datetime('now') WHERE id = ?",
            (ra["date"], ra["day_of_week"], b_id),
        )
        await c.execute(
            "UPDATE workouts SET date = ?, day_of_week = ?, modified_at = datetime('now') WHERE id = ?",
            (rb["date"], rb["day_of_week"], a_id),
        )
        await c.commit()
    a = await get_by_id(a_id)
    b = await get_by_id(b_id)
    assert a and b
    return a, b

async def reset_workout(workout_id: int) -> Workout | None:
    async with connect() as c:
        await c.execute("BEGIN")
        try:
            row = await (await c.execute(
                "SELECT * FROM workouts WHERE id = ?", (workout_id,)
            )).fetchone()
            if not row:
                return None
            original = row["original_date"]
            # recompute day_of_week from original_date :
            # Monday of week = week.start_date, so dow = (original - week.start) + 1
            wrow = await (await c.execute(
                "SELECT start_date FROM weeks WHERE id = ?", (row["week_id"],)
            )).fetchone()
            from datetime import date as Date
            start = Date.fromisoformat(wrow["start_date"])
            orig_d = Date.fromisoformat(original)
            dow = (orig_d - start).days + 1
            week_id = row["week_id"]
            # cascade reset: move reset target + any occupant of its original slot to -1,
            # then restore the reset target, then cascade-reset all displaced workouts
            # (handles multi-swap chains by resetting occupant to its own original_date)
            # Step 1: park the occupant of target slot (if any) at day_of_week = -1
            await c.execute(
                "UPDATE workouts SET day_of_week = -1 WHERE week_id = ? AND day_of_week = ? AND id != ?",
                (week_id, dow, workout_id),
            )
            # Step 2: place reset target at its original slot
            await c.execute(
                "UPDATE workouts SET date = ?, day_of_week = ?, status = 'planned', "
                "modified_at = datetime('now') WHERE id = ?",
                (original, dow, workout_id),
            )
            # Step 3: cascade — restore ALL workouts in the week that are now at day_of_week = -1
            # (could be multiple if prior swaps displaced others).
            # This handles the typical swap-then-reset case and chained swap-reset scenarios.
            displaced_rows = await (await c.execute(
                "SELECT id, original_date FROM workouts WHERE week_id = ? AND day_of_week = -1",
                (week_id,),
            )).fetchall()
            for disp in displaced_rows:
                disp_orig = Date.fromisoformat(disp["original_date"])
                disp_dow = (disp_orig - start).days + 1
                await c.execute(
                    "UPDATE workouts SET date = original_date, day_of_week = ?, "
                    "modified_at = datetime('now') WHERE id = ?",
                    (disp_dow, disp["id"]),
                )
            await c.commit()
        except Exception:
            # connection context manager will rollback on exit; re-raise
            raise
    return await get_by_id(workout_id)

async def reset_all() -> int:
    async with connect() as c:
        cur = await c.execute(
            "SELECT w.id, w.original_date, wk.start_date "
            "FROM workouts w JOIN weeks wk ON wk.id = w.week_id"
        )
        rows = await cur.fetchall()
        from datetime import date as Date
        count = 0
        for r in rows:
            start = Date.fromisoformat(r["start_date"])
            orig = Date.fromisoformat(r["original_date"])
            dow = (orig - start).days + 1
            await c.execute(
                "UPDATE workouts SET date = ?, day_of_week = ?, status = 'planned', "
                "modified_at = datetime('now') WHERE id = ?",
                (r["original_date"], dow, r["id"]),
            )
            count += 1
        await c.commit()
    return count
