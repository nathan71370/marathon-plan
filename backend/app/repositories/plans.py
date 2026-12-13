# backend/app/repositories/plans.py
import json
from app.db import connect
from app.models.domain import Plan

async def get_plan() -> Plan | None:
    async with connect() as c:
        row = await (await c.execute("SELECT * FROM plans LIMIT 1")).fetchone()
    if row is None:
        return None
    return Plan(
        id=row["id"], name=row["name"], race_date=row["race_date"],
        race_name=row["race_name"], goal_time=row["goal_time"],
        target_pace=row["target_pace"], vma_kmh=row["vma_kmh"],
        hr_max=row["hr_max"], zones_json=json.loads(row["zones_json"]),
        created_at=row["created_at"],
    )


async def get_plan_start_date() -> str | None:
    """Return earliest `weeks.start_date` (YYYY-MM-DD) or None if no plan/weeks."""
    async with connect() as c:
        row = await (await c.execute(
            "SELECT MIN(start_date) AS d FROM weeks"
        )).fetchone()
    return row["d"] if row and row["d"] else None


async def get_physiology() -> dict | None:
    """Return {fc_max, vma_kmh, zones} for the single plan row, or None.

    Zone keys are normalised to lowercase (z1..z5). Legacy DBs seeded from
    the xlsx loader store uppercase keys (Z1..Z5); the PUT endpoint only
    accepts lowercase. Normalising on GET makes the frontend work on both
    shapes without a schema migration.
    """
    async with connect() as c:
        row = await (await c.execute(
            "SELECT hr_max, vma_kmh, zones_json FROM plans ORDER BY id LIMIT 1"
        )).fetchone()
    if not row:
        return None
    zones_raw = json.loads(row["zones_json"] or "{}")
    zones = {k.lower(): v for k, v in zones_raw.items()}
    return {
        "fc_max": row["hr_max"],
        "vma_kmh": row["vma_kmh"],
        "zones": zones,
    }


async def update_physiology(fc_max: int, vma_kmh: float, zones: dict) -> None:
    async with connect() as c:
        await c.execute(
            "UPDATE plans SET hr_max = ?, vma_kmh = ?, zones_json = ? "
            "WHERE id = (SELECT id FROM plans ORDER BY id LIMIT 1)",
            (fc_max, vma_kmh, json.dumps(zones)),
        )
        await c.commit()
