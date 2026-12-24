"""Tune-up races: a shorter race run during the plan.

Adding one turns its day into the race and lightens the days around it
(nothing hard before, a rest or a recovery jog after). What was there is
kept, so the race can be taken out again. Its result, typed by hand or read
from the matched run, re-anchors the estimated race time (see `estimate`).
"""
from __future__ import annotations

import json
from datetime import date, timedelta

from app.db import connect
from app.engine.generator import _T, _km, _pace_of, _race_fraction, _range, _step, easy_run, pace_text, shakeout
from app.services.estimate import official_distance

KIND = "tuneup_race"
# The goal race needs its own taper: no other race in its last two weeks.
MIN_DAYS_BEFORE_GOAL = 14

_TEXT = {
    "fr": {"race": "Course de préparation\nAllure cible {pace}/km", "note": "Course de préparation ({km} km) : semaine allégée."},
    "en": {"race": "Tune-up race\nTarget pace {pace}/km", "note": "Tune-up race ({km} km): lighter week."},
}


class TuneUpError(ValueError):
    def __init__(self, code: str, status: int = 422) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


def target_pace_s(vma_kmh: float, distance_km: float) -> float:
    """Pace the runner's VMA allows over the distance."""
    return _pace_of(vma_kmh * _race_fraction(official_distance(distance_km)))


def race_session(distance_km: float, pace_s: float, lang: str) -> dict:
    km = round(distance_km, 1)
    text = _TEXT.get(lang, _TEXT["fr"])["race"].format(pace=pace_text(pace_s))
    return {
        "kind": KIND,
        "distance_km": km,
        "description": f"{_km(km)} km\n{text}",
        "structure": {
            "kind": KIND, "total_distance_km": km, "estimated_duration_s": None,
            "steps": [_step("active", m=int(official_distance(distance_km) * 1000), target=_range(pace_s))],
        },
    }


def lighter_session(kind: str, km: float | None, offset: int, race_km: float, lang: str) -> dict | None:
    """What a session becomes `offset` days from the race (negative: before).
    `None`: it stays as it is."""
    t = _T.get(lang, _T["fr"])
    if kind in ("rest", "race", KIND) or not km:
        return None
    if offset == -1:
        return shakeout(t)
    if offset < 0:
        if kind == "footing_souple":
            return None
        if kind == "easy":
            return easy_run(float(round(max(4.0, km * 0.8))), t)
        # no quality session nor long run in the days before
        return easy_run(float(round(max(4.0, min(km * 0.6, 10.0)))), t)
    if offset == 1:
        # the day after: nothing after a long race, a short jog after a short one
        if race_km >= 15:
            return {"kind": "rest", "distance_km": None, "description": t["rest"], "structure": None}
        return easy_run(float(round(max(4.0, min(km, 6.0)))), t, recovery=True)
    return easy_run(float(round(max(4.0, min(km * 0.7, 12.0)))), t)


def _same(row, session: dict) -> bool:
    return row["kind"] == session["kind"] and row["distance_km"] == session["distance_km"]


async def _refresh_week_km(c, week_ids: set[int]) -> None:
    for week_id in week_ids:
        await c.execute(
            "UPDATE weeks SET planned_km = (SELECT ROUND(COALESCE(SUM(distance_km), 0), 1) "
            "FROM workouts WHERE week_id = ?) WHERE id = ?",
            (week_id, week_id),
        )


async def _write(c, workout_id: int, session: dict) -> None:
    await c.execute(
        "UPDATE workouts SET kind = ?, distance_km = ?, description = ?, structure_json = ?, "
        "modified_at = datetime('now') WHERE id = ?",
        (session["kind"], session["distance_km"], session["description"],
         json.dumps(session["structure"]) if session["structure"] else None, workout_id),
    )


async def add(day: date, distance_km: float, lang: str, today: date) -> dict:
    async with connect() as c:
        plan = await (await c.execute("SELECT * FROM plans LIMIT 1")).fetchone()
        if plan is None:
            raise TuneUpError("plan_not_seeded", 404)
        if day < today:
            raise TuneUpError("tuneup_in_past")
        goal_day = date.fromisoformat(plan["race_date"])
        if day > goal_day - timedelta(days=MIN_DAYS_BEFORE_GOAL):
            raise TuneUpError("tuneup_too_late")
        goal = await (await c.execute(
            "SELECT distance_km FROM workouts WHERE kind = 'race' AND distance_km > 0 "
            "ORDER BY date DESC LIMIT 1"
        )).fetchone()
        if goal and distance_km >= goal["distance_km"] - 0.5:
            raise TuneUpError("tuneup_too_long")
        target = await (await c.execute(
            "SELECT * FROM workouts WHERE date = ? LIMIT 1", (day.isoformat(),)
        )).fetchone()
        if target is None:
            raise TuneUpError("tuneup_outside_plan")
        linked = {r[0] for r in await (await c.execute(
            "SELECT DISTINCT workout_id FROM activities WHERE workout_id IS NOT NULL"
        )).fetchall()}
        if target["status"] != "planned" or target["id"] in linked or target["kind"] in ("race", KIND):
            raise TuneUpError("tuneup_day_taken", 409)
        if await (await c.execute(
            "SELECT 1 FROM workouts WHERE week_id = ? AND kind = ? LIMIT 1", (target["week_id"], KIND)
        )).fetchone():
            raise TuneUpError("tuneup_week_taken", 409)

        # The race's week, and the day after when the race closes the week.
        around = await (await c.execute(
            "SELECT * FROM workouts WHERE (week_id = ? OR date = ?) AND id != ? ORDER BY date",
            (target["week_id"], (day + timedelta(days=1)).isoformat(), target["id"]),
        )).fetchall()
        pace_s = target_pace_s(plan["vma_kmh"], distance_km)
        changes: list[tuple] = [(target, race_session(distance_km, pace_s, lang))]
        for w in around:
            w_day = date.fromisoformat(w["date"])
            if w_day < today or w["status"] != "planned" or w["id"] in linked:
                continue
            session = lighter_session(w["kind"], w["distance_km"], (w_day - day).days, distance_km, lang)
            if session is not None and not _same(w, session):
                changes.append((w, session))

        week = await (await c.execute("SELECT id, notes FROM weeks WHERE id = ?", (target["week_id"],))).fetchone()
        before = {
            "week": {"id": week["id"], "notes": week["notes"]},
            "workouts": [
                {"workout_id": w["id"], "kind": w["kind"], "distance_km": w["distance_km"],
                 "description": w["description"], "structure_json": w["structure_json"]}
                for w, _ in changes
            ],
        }
        for w, session in changes:
            await _write(c, w["id"], session)
        km_text = _km(round(distance_km, 1))
        note = _TEXT.get(lang, _TEXT["fr"])["note"].format(km=km_text if lang == "en" else km_text.replace(".", ","))
        await c.execute("UPDATE weeks SET notes = ? WHERE id = ?", (note, week["id"]))
        await _refresh_week_km(c, {w["week_id"] for w, _ in changes})
        cur = await c.execute(
            "INSERT INTO tuneup_races (workout_id, distance_km, before_json) VALUES (?, ?, ?)",
            (target["id"], round(distance_km, 1), json.dumps(before, ensure_ascii=False)),
        )
        await c.commit()
        tuneup_id = cur.lastrowid
    return {"id": tuneup_id, "changed": len(changes)}


async def remove(tuneup_id: int) -> None:
    """Take the race out and put the week back as it was. Sessions run or
    ticked since are left alone."""
    async with connect() as c:
        row = await (await c.execute(
            "SELECT t.*, w.status FROM tuneup_races t JOIN workouts w ON w.id = t.workout_id WHERE t.id = ?",
            (tuneup_id,),
        )).fetchone()
        if row is None:
            raise TuneUpError("not_found", 404)
        linked = {r[0] for r in await (await c.execute(
            "SELECT DISTINCT workout_id FROM activities WHERE workout_id IS NOT NULL"
        )).fetchall()}
        if row["status"] != "planned" or row["workout_id"] in linked or row["result_s"]:
            raise TuneUpError("tuneup_done", 409)
        before = json.loads(row["before_json"])
        week_ids: set[int] = set()
        for item in before["workouts"]:
            w = await (await c.execute(
                "SELECT week_id, status FROM workouts WHERE id = ?", (item["workout_id"],)
            )).fetchone()
            if w is None or w["status"] != "planned" or item["workout_id"] in linked:
                continue
            await c.execute(
                "UPDATE workouts SET kind = ?, distance_km = ?, description = ?, structure_json = ?, "
                "modified_at = datetime('now') WHERE id = ?",
                (item["kind"], item["distance_km"], item["description"], item["structure_json"],
                 item["workout_id"]),
            )
            week_ids.add(w["week_id"])
        await c.execute("UPDATE weeks SET notes = ? WHERE id = ?", (before["week"]["notes"], before["week"]["id"]))
        await _refresh_week_km(c, week_ids)
        await c.execute("DELETE FROM tuneup_races WHERE id = ?", (tuneup_id,))
        await c.commit()


async def set_result(tuneup_id: int, time_s: int | None, today: date) -> None:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT w.date FROM tuneup_races t JOIN workouts w ON w.id = t.workout_id WHERE t.id = ?",
            (tuneup_id,),
        )).fetchone()
        if row is None:
            raise TuneUpError("not_found", 404)
        if time_s is not None and date.fromisoformat(row["date"]) > today:
            raise TuneUpError("tuneup_not_run", 409)
        await c.execute("UPDATE tuneup_races SET result_s = ? WHERE id = ?", (time_s, tuneup_id))
        await c.commit()


def run_time_s(distance_km: float, run_distance_m: int, run_duration_s: int) -> int | None:
    """Race time a matched run gives. A watch reads a little long or short:
    then the duration is the race time. A run that clearly holds more (the
    warm-up) or less gives its pace over the distance."""
    if run_distance_m <= 0 or run_duration_s <= 0:
        return None
    official = official_distance(distance_km)
    ratio = run_distance_m / 1000 / official
    if 0.95 <= ratio <= 1.08:
        return run_duration_s
    if ratio < 0.5:
        return None
    return round(run_duration_s / (run_distance_m / 1000) * official)


async def list_all() -> list[dict]:
    """Every tune-up race, oldest first, with its result when it has one:
    the time typed by hand, else the one of the matched run."""
    async with connect() as c:
        plan = await (await c.execute("SELECT vma_kmh FROM plans LIMIT 1")).fetchone()
        rows = await (await c.execute(
            """
            SELECT t.id, t.workout_id, t.distance_km, t.result_s, w.date, w.status, wk.number,
                   (SELECT a.distance_m FROM activities a WHERE a.workout_id = w.id
                    ORDER BY a.distance_m DESC LIMIT 1) AS run_m,
                   (SELECT a.duration_s FROM activities a WHERE a.workout_id = w.id
                    ORDER BY a.distance_m DESC LIMIT 1) AS run_s
            FROM tuneup_races t
            JOIN workouts w ON w.id = t.workout_id
            JOIN weeks wk ON wk.id = w.week_id
            ORDER BY w.date
            """
        )).fetchall()
    out = []
    for r in rows:
        from_run = run_time_s(r["distance_km"], r["run_m"] or 0, r["run_s"] or 0)
        result = r["result_s"] or from_run
        pace = target_pace_s(plan["vma_kmh"], r["distance_km"]) if plan else None
        out.append({
            "id": r["id"],
            "workout_id": r["workout_id"],
            "date": r["date"],
            "week_number": r["number"],
            "distance_km": r["distance_km"],
            "target_pace": pace_text(pace) if pace else None,
            "target_s": round(pace * official_distance(r["distance_km"])) if pace else None,
            "result_s": result,
            "result_source": "manual" if r["result_s"] else "run" if from_run else None,
            "removable": r["status"] == "planned" and r["run_m"] is None and not r["result_s"],
        })
    return out
