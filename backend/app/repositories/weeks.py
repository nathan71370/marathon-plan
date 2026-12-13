# backend/app/repositories/weeks.py
from datetime import date
from app.db import connect
from app.models.domain import Week

def _row_to_week(row) -> Week:
    return Week(**{k: row[k] for k in row.keys()})

async def list_weeks(plan_id: int) -> list[Week]:
    async with connect() as c:
        rows = await (await c.execute(
            "SELECT * FROM weeks WHERE plan_id = ? ORDER BY number", (plan_id,)
        )).fetchall()
    return [_row_to_week(r) for r in rows]

async def get_week_by_number(plan_id: int, number: int) -> Week | None:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT * FROM weeks WHERE plan_id = ? AND number = ?", (plan_id, number)
        )).fetchone()
    return _row_to_week(row) if row else None

async def get_week_containing_date(plan_id: int, d: date) -> Week | None:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT * FROM weeks WHERE plan_id = ? AND ? BETWEEN start_date AND end_date",
            (plan_id, d.isoformat()),
        )).fetchone()
    return _row_to_week(row) if row else None
