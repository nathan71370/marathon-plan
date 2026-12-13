"""Pure aggregation queries for Phase 5 stats endpoints."""
from __future__ import annotations

import json
from typing import TypedDict

from app.db import connect


class WeekStat(TypedDict):
    week_number: int
    phase: str
    km_planned: float
    km_actual: float
    avg_hr: int | None
    avg_pace_s_per_km: int | None
    z2_pct: float | None


async def weekly_stats(weeks: int) -> list[WeekStat]:
    """Return up to `weeks` most recent weeks with planned + actual.

    Actual numbers come from matched activities (workout_id IS NOT NULL).
    avg_hr / avg_pace / z2_pct are weighted by duration across the week.
    """
    async with connect() as c:
        week_rows = await (await c.execute(
            "SELECT id, number, phase, planned_km FROM weeks "
            "ORDER BY number DESC LIMIT ?",
            (weeks,),
        )).fetchall()

        out: list[WeekStat] = []
        for w in week_rows:
            acts = await (await c.execute(
                """
                SELECT a.distance_m, a.duration_s, a.avg_hr, a.avg_pace_s_per_km,
                       a.hr_zones_json
                FROM activities a
                JOIN workouts wk ON wk.id = a.workout_id
                WHERE wk.week_id = ?
                """,
                (w["id"],),
            )).fetchall()

            total_m = sum(a["distance_m"] for a in acts)
            total_s = sum(a["duration_s"] for a in acts)
            if acts:
                hr_num = sum((a["avg_hr"] or 0) * a["duration_s"] for a in acts)
                hr_den = sum(a["duration_s"] for a in acts if a["avg_hr"] is not None)
                avg_hr = round(hr_num / hr_den) if hr_den else None
                pace_num = sum(a["avg_pace_s_per_km"] * a["duration_s"] for a in acts)
                avg_pace = round(pace_num / total_s) if total_s else None
                z2_s = 0
                for a in acts:
                    if a["hr_zones_json"]:
                        zones = json.loads(a["hr_zones_json"])
                        z2_s += int(zones.get("z2", 0))
                z2_pct = (z2_s / total_s * 100) if total_s else None
            else:
                avg_hr = avg_pace = z2_pct = None

            out.append(WeekStat(
                week_number=w["number"],
                phase=w["phase"],
                km_planned=w["planned_km"],
                km_actual=round(total_m / 1000, 2),
                avg_hr=avg_hr,
                avg_pace_s_per_km=avg_pace,
                z2_pct=round(z2_pct, 1) if z2_pct is not None else None,
            ))
    return out


class TrendPoint(TypedDict):
    date: str
    value: float


class WeeklyVolumePoint(TypedDict):
    week_number: int
    value: float


class Trends(TypedDict):
    cardiac_drift_trend: list[TrendPoint]
    easy_pace_trend: list[TrendPoint]
    weekly_volume_trend: list[WeeklyVolumePoint]


EASY_KINDS = ("easy", "footing_souple", "long_run")


async def trends() -> Trends:
    async with connect() as c:
        drift_rows = await (await c.execute(
            "SELECT substr(start_time,1,10) AS d, hr_drift_pct "
            "FROM activities WHERE hr_drift_pct IS NOT NULL "
            "ORDER BY start_time ASC"
        )).fetchall()
        drift = [TrendPoint(date=r["d"], value=float(r["hr_drift_pct"])) for r in drift_rows]

        placeholders = ",".join("?" * len(EASY_KINDS))
        easy_rows = await (await c.execute(
            f"""
            SELECT substr(a.start_time,1,10) AS d, a.avg_pace_s_per_km
            FROM activities a
            JOIN workouts wk ON wk.id = a.workout_id
            WHERE wk.kind IN ({placeholders})
            ORDER BY a.start_time ASC
            """,
            EASY_KINDS,
        )).fetchall()
        pace = [TrendPoint(date=r["d"], value=float(r["avg_pace_s_per_km"])) for r in easy_rows]

        vol_rows = await (await c.execute(
            """
            SELECT w.number AS n, COALESCE(SUM(a.distance_m), 0) AS m
            FROM weeks w
            LEFT JOIN workouts wk ON wk.week_id = w.id
            LEFT JOIN activities a ON a.workout_id = wk.id
            GROUP BY w.id
            ORDER BY w.number ASC
            """
        )).fetchall()
        vol = [WeeklyVolumePoint(week_number=r["n"], value=round(r["m"]/1000, 2))
               for r in vol_rows]

    return Trends(
        cardiac_drift_trend=drift,
        easy_pace_trend=pace,
        weekly_volume_trend=vol,
    )


class PhaseLoad(TypedDict):
    phase: str
    weeks_count: int
    km_planned_total: float
    km_actual_total: float
    km_per_week_avg: float
    z2_pct: float | None
    z3plus_pct: float | None


async def by_phase() -> list[PhaseLoad]:
    async with connect() as c:
        rows = await (await c.execute(
            """
            SELECT w.phase AS phase,
                   COALESCE(SUM(a.distance_m), 0) AS m_actual,
                   COALESCE(SUM(a.duration_s), 0) AS s_total,
                   GROUP_CONCAT(a.hr_zones_json, '||') AS zones_blob
            FROM weeks w
            LEFT JOIN workouts wk ON wk.week_id = w.id
            LEFT JOIN activities a ON a.workout_id = wk.id
            GROUP BY w.phase
            ORDER BY MIN(w.number)
            """
        )).fetchall()

        planned = {r["phase"]: (r["wc"], r["km"]) for r in await (await c.execute(
            "SELECT phase, COUNT(*) AS wc, COALESCE(SUM(planned_km), 0) AS km "
            "FROM weeks GROUP BY phase"
        )).fetchall()}

    out: list[PhaseLoad] = []
    for r in rows:
        phase = r["phase"]
        weeks_count, km_planned = planned.get(phase, (0, 0))
        m_actual = r["m_actual"] or 0
        s_total = r["s_total"] or 0
        z2_s = 0
        z3plus_s = 0
        if r["zones_blob"]:
            for chunk in r["zones_blob"].split("||"):
                if not chunk:
                    continue
                try:
                    z = json.loads(chunk)
                except json.JSONDecodeError:
                    continue
                z2_s += int(z.get("z2", 0))
                z3plus_s += int(z.get("z3", 0)) + int(z.get("z4", 0)) + int(z.get("z5", 0))
        z2_pct = (z2_s / s_total * 100) if s_total else None
        z3plus_pct = (z3plus_s / s_total * 100) if s_total else None
        out.append(PhaseLoad(
            phase=phase,
            weeks_count=weeks_count,
            km_planned_total=km_planned,
            km_actual_total=round(m_actual / 1000, 2),
            km_per_week_avg=round(km_planned / weeks_count, 1) if weeks_count else 0.0,
            z2_pct=round(z2_pct, 1) if z2_pct is not None else None,
            z3plus_pct=round(z3plus_pct, 1) if z3plus_pct is not None else None,
        ))
    return out
