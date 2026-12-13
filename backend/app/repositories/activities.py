"""Activities repository: CRUD for Garmin-pulled activities."""
from __future__ import annotations

import json
from datetime import datetime

from app.db import connect
from app.models.activity import Activity, Split, Verdict
from app.util.dates import local_date_of


def _row_to_activity(row) -> Activity:
    hr_zones = json.loads(row["hr_zones_json"]) if row["hr_zones_json"] else {}
    hr_zones_plan = (
        json.loads(row["hr_zones_plan_json"]) if row["hr_zones_plan_json"] else {}
    )
    splits_raw = json.loads(row["splits_json"]) if row["splits_json"] else []
    splits = [Split(**s) for s in splits_raw]
    verdict = None
    if row["verdict_json"]:
        verdict = Verdict(**json.loads(row["verdict_json"]))
    return Activity(
        id=row["id"],
        workout_id=row["workout_id"],
        match_source=row["match_source"],
        start_time=datetime.fromisoformat(row["start_time"]),
        local_date=row["local_date"],
        type=row["type"],
        distance_m=row["distance_m"],
        duration_s=row["duration_s"],
        avg_pace_s_per_km=row["avg_pace_s_per_km"],
        avg_hr=row["avg_hr"],
        max_hr=row["max_hr"],
        avg_cadence_spm=row["avg_cadence_spm"],
        avg_stride_length_cm=row["avg_stride_length_cm"],
        avg_gct_ms=row["avg_gct_ms"],
        avg_vertical_osc_mm=row["avg_vertical_osc_mm"],
        avg_vertical_ratio=row["avg_vertical_ratio"],
        avg_power_w=row["avg_power_w"],
        calories=row["calories"],
        elevation_gain_m=row["elevation_gain_m"],
        training_effect_aerobic=row["training_effect_aerobic"],
        training_effect_anaerobic=row["training_effect_anaerobic"],
        hr_zones=hr_zones,
        hr_zones_plan=hr_zones_plan,
        splits=splits,
        hr_drift_pct=row["hr_drift_pct"],
        verdict=verdict,
        fetched_at=datetime.fromisoformat(row["fetched_at"]) if row["fetched_at"] else None,
    )


async def insert(a: Activity, *, raw_fit_blob: bytes | None = None) -> None:
    async with connect() as c:
        await c.execute(
            """
            INSERT OR IGNORE INTO activities (
                id, workout_id, start_time, type, distance_m, duration_s,
                avg_pace_s_per_km, avg_hr, max_hr, avg_cadence_spm,
                avg_stride_length_cm, avg_gct_ms, avg_vertical_osc_mm,
                avg_vertical_ratio, avg_power_w, calories, elevation_gain_m,
                training_effect_aerobic, training_effect_anaerobic,
                hr_zones_json, hr_zones_plan_json, splits_json, hr_drift_pct,
                verdict_json, raw_fit_blob, local_date, match_source
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                a.id, a.workout_id, a.start_time.isoformat(), a.type,
                a.distance_m, a.duration_s, a.avg_pace_s_per_km,
                a.avg_hr, a.max_hr, a.avg_cadence_spm,
                a.avg_stride_length_cm, a.avg_gct_ms, a.avg_vertical_osc_mm,
                a.avg_vertical_ratio, a.avg_power_w, a.calories,
                a.elevation_gain_m, a.training_effect_aerobic, a.training_effect_anaerobic,
                json.dumps(a.hr_zones) if a.hr_zones else None,
                json.dumps(a.hr_zones_plan) if a.hr_zones_plan else None,
                json.dumps([s.model_dump() for s in a.splits]) if a.splits else None,
                a.hr_drift_pct,
                a.verdict.model_dump_json() if a.verdict else None,
                raw_fit_blob,
                (a.local_date or local_date_of(a.start_time)).isoformat(),
                a.match_source,
            ),
        )
        await c.commit()


async def get(activity_id: str) -> Activity | None:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT * FROM activities WHERE id = ?", (activity_id,)
        )).fetchone()
    return _row_to_activity(row) if row else None


async def exists(activity_id: str) -> bool:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT 1 FROM activities WHERE id = ?", (activity_id,)
        )).fetchone()
    return row is not None


async def list_activities(
    *, since: datetime | None = None, matched: bool | None = None
) -> list[Activity]:
    q = "SELECT * FROM activities WHERE 1=1"
    params: list = []
    if since is not None:
        q += " AND start_time >= ?"
        params.append(since.isoformat())
    if matched is True:
        q += " AND workout_id IS NOT NULL"
    elif matched is False:
        q += " AND workout_id IS NULL"
    q += " ORDER BY start_time DESC"
    async with connect() as c:
        rows = await (await c.execute(q, params)).fetchall()
    return [_row_to_activity(r) for r in rows]


async def list_by_workout(workout_id: int) -> list[Activity]:
    async with connect() as c:
        rows = await (await c.execute(
            "SELECT * FROM activities WHERE workout_id = ? ORDER BY start_time",
            (workout_id,),
        )).fetchall()
    return [_row_to_activity(r) for r in rows]


async def list_unmatched_auto() -> list[Activity]:
    """Activities without a session that nobody unlinked by hand."""
    async with connect() as c:
        rows = await (await c.execute(
            "SELECT * FROM activities WHERE workout_id IS NULL AND match_source IS NULL "
            "ORDER BY start_time"
        )).fetchall()
    return [_row_to_activity(r) for r in rows]


async def fetch_blob_with_existence(activity_id: str) -> tuple[bool, bytes | None]:
    """Return `(exists, blob_or_None)` in a single query.

    Lets the /raw endpoint distinguish 'activity not found' from 'activity
    found but no blob stored' without two round-trips.
    """
    async with connect() as c:
        row = await (await c.execute(
            "SELECT raw_fit_blob FROM activities WHERE id = ?", (activity_id,)
        )).fetchone()
    if row is None:
        return (False, None)
    return (True, row["raw_fit_blob"])


async def update_hr_zones_plan(activity_id: str, zones_plan: dict[str, int]) -> None:
    async with connect() as c:
        await c.execute(
            "UPDATE activities SET hr_zones_plan_json = ? WHERE id = ?",
            (json.dumps(zones_plan) if zones_plan else None, activity_id),
        )
        await c.commit()


async def iter_activities_with_blob() -> list[tuple[str, bytes | None]]:
    """Return `[(activity_id, raw_fit_blob), ...]` for every activity that has a FIT blob."""
    async with connect() as c:
        rows = await (await c.execute(
            "SELECT id, raw_fit_blob FROM activities WHERE raw_fit_blob IS NOT NULL"
        )).fetchall()
    return [(r["id"], r["raw_fit_blob"]) for r in rows]
