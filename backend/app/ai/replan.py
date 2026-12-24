"""Recalculating the sessions to come from the sessions done.

The AI coach gets the plan, what was really run (distance, pace, heart rate,
drift, verdict of each session) and the sessions still planned. It answers
with the sessions it would change and why. Nothing is written to the plan
here: the answer becomes a proposal the runner reviews, applies (all or part)
and can undo.

Only sessions still ahead and untouched can change: from today on, status
`planned`, no activity linked, and never the race itself.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from app.db import connect
from app.models.workout_structure import WorkoutStructure
from app.settings import settings

KINDS = ["easy", "intervals", "tempo", "long_run", "race_specific", "footing_souple"]
ALLOWED_KINDS = [*KINDS, "rest"]
MAX_SESSION_KM = 45.0
# Weeks of history given session by session; older ones are summed up.
DETAILED_WEEKS = 8
_PACE = re.compile(r"^\d{1,2}:[0-5]\d$")

_NULLABLE_INT = {"anyOf": [{"type": "integer"}, {"type": "null"}]}
_NULLABLE_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}

_SIMPLE_STEP = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": ["warmup", "active", "recovery", "cooldown"]},
        "distance_m": _NULLABLE_INT,
        "duration_s": _NULLABLE_INT,
        "target_kind": {
            "type": "string",
            "enum": ["none", "pace", "pace_range", "hr_zone", "hr_range", "effort"],
        },
        "pace": _NULLABLE_STR,
        "pace_min": _NULLABLE_STR,
        "pace_max": _NULLABLE_STR,
        "hr_zone": {"anyOf": [
            {"type": "string", "enum": ["Z1", "Z2", "Z3", "Z4", "Z5"]}, {"type": "null"},
        ]},
        "hr_min": _NULLABLE_INT,
        "hr_max": _NULLABLE_INT,
        "effort": {"anyOf": [
            {"type": "string", "enum": ["easy", "souple", "vite"]}, {"type": "null"},
        ]},
        "note": _NULLABLE_STR,
    },
    "required": [
        "type", "distance_m", "duration_s", "target_kind", "pace", "pace_min",
        "pace_max", "hr_zone", "hr_min", "hr_max", "effort", "note",
    ],
    "additionalProperties": False,
}

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "changes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "workout_id": {"type": "integer"},
                    "reason": {"type": "string"},
                    "kind": {"type": "string", "enum": ALLOWED_KINDS},
                    "distance_km": {"type": "number"},
                    "description": {"type": "string"},
                    "steps": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "repeat": {"type": "integer"},
                                "children": {"type": "array", "items": _SIMPLE_STEP},
                            },
                            "required": ["repeat", "children"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": [
                    "workout_id", "reason", "kind", "distance_km", "description", "steps",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": ["summary", "changes"],
    "additionalProperties": False,
}

SYSTEM = """You are an experienced marathon coach reviewing one runner's training plan part-way through.

You receive a JSON document: the plan (race, goal, paces, heart-rate zones), the history (what was planned and what was really run, with pace, heart rate, cardiac drift and an automatic verdict for each session), runs done outside the plan, the sessions still to come, and sometimes a note from the runner. Your job is to adjust the sessions still to come so the plan fits the runner as they actually are today, and to explain your reasoning to them.

How to judge:
- Look for patterns over several sessions, not one bad day: paces consistently missed or beaten, heart rate above the target zone on easy runs, drift that keeps rising on long runs, sessions skipped or cut short, weekly volume well under or over plan.
- If training is on track, change little or nothing. An empty list of changes is a good answer when the plan still fits; say so in the summary.
- If the runner is behind (missed sessions, signs of fatigue, a note about pain or illness), ease the load before rebuilding it: do not try to catch up missed volume. Take any mention of pain or injury seriously: reduce or replace the hard sessions and recommend seeing a professional, without diagnosing.
- If the runner is clearly ahead, you may make the quality sessions a little more demanding, with restraint: the goal time is the runner's choice, not yours to change.
- Keep the shape of the plan: its phases, its taper before the race, its long run day, its rest days, roughly one hard session followed by easier days. Keep weekly volume from rising more than about 10 % from one week to the next. Never touch the race itself.

What you can change: only sessions listed under "upcoming" (use their workout_id). For each one you change, give the whole new session:
- kind: one of the plan's kinds, or "rest" to turn the day into a rest day (then distance_km 0, no steps).
- distance_km: the total distance, warm-up and cool-down included.
- description: one or two lines in the same language and style as the plan's existing descriptions, since the runner reads it on the day.
- steps: the structure sent to the runner's watch, in order. Each entry is a block repeated `repeat` times (1 for a plain step) made of simple steps. Each simple step has exactly one of distance_m or duration_s (the other null) and a target: set target_kind and fill only the matching fields (pace as "m:ss" per km; pace_range with pace_min the faster bound and pace_max the slower one; hr_zone "Z1".."Z5"; hr_range in bpm; effort), leaving the others null. Build paces from the plan's own paces and zones and from what the runner actually ran. The steps should add up to about distance_km.
- reason: one or two sentences for the runner, saying what in their sessions led to this change.

Do not list a session you leave as it is. Write the summary and every reason in {language}, addressed to the runner, plain and specific: what you saw in their sessions, what you changed overall, what to watch next. The description field stays in the plan's own language."""


def _today() -> date:
    return datetime.now(ZoneInfo(settings.tz)).date()


def _pace_text(seconds_per_km: int | None) -> str | None:
    if not seconds_per_km:
        return None
    return f"{seconds_per_km // 60}:{seconds_per_km % 60:02d}"


def _target_to_model(step: dict) -> dict | None:
    kind = step.get("target_kind")
    if kind == "pace":
        return {"kind": "pace", "value": step.get("pace")}
    if kind == "pace_range":
        return {"kind": "pace_range", "min": step.get("pace_min"), "max": step.get("pace_max")}
    if kind == "hr_zone":
        return {"kind": "hr_zone", "zone": step.get("hr_zone")}
    if kind == "hr_range":
        return {"kind": "hr_range", "min": step.get("hr_min"), "max": step.get("hr_max")}
    if kind == "effort":
        return {"kind": "effort", "label": step.get("effort")}
    return None


def _simple_step(step: dict) -> dict:
    target = _target_to_model(step)
    if target is not None:
        for key in ("value", "min", "max"):
            v = target.get(key)
            if target["kind"] in ("pace", "pace_range") and key in target and (
                not isinstance(v, str) or not _PACE.match(v)
            ):
                raise ValueError("bad pace")
        if any(v is None for v in target.values()):
            raise ValueError("incomplete target")
    distance, duration = step.get("distance_m"), step.get("duration_s")
    # Exactly one of the two: a model that fills both meant the distance.
    if distance and duration:
        duration = None
    return {
        "type": step.get("type"),
        "distance_m": distance or None,
        "duration_s": duration or None,
        "target": target,
        "note": step.get("note") or None,
    }


def build_structure(kind: str, distance_km: float, steps: list[dict]) -> WorkoutStructure:
    """The model's flat steps as the plan's own structure. Raises ValueError
    (pydantic's ValidationError is one) when they do not make a valid session."""
    out: list[dict] = []
    for block in steps:
        children = [_simple_step(s) for s in block.get("children") or []]
        if not children:
            raise ValueError("empty block")
        repeat = block.get("repeat") or 1
        if repeat <= 1 and len(children) == 1:
            out.append(children[0])
        elif repeat <= 1:
            out.extend(children)
        else:
            out.append({"type": "interval_set", "reps": repeat, "children": children})
    if not out:
        raise ValueError("no steps")
    return WorkoutStructure.model_validate(
        {"kind": kind, "total_distance_km": distance_km, "steps": out}
    )


async def load_context() -> dict | None:
    """Everything the coach reads, plus `changeable`: the sessions it may
    change, by id. None when there is no plan."""
    today = _today()
    async with connect() as c:
        plan = await (await c.execute("SELECT * FROM plans ORDER BY id LIMIT 1")).fetchone()
        if plan is None:
            return None
        weeks = await (await c.execute(
            "SELECT * FROM weeks WHERE plan_id = ? ORDER BY number", (plan["id"],)
        )).fetchall()
        workouts = await (await c.execute(
            "SELECT w.* FROM workouts w JOIN weeks k ON k.id = w.week_id "
            "WHERE k.plan_id = ? ORDER BY w.date, w.id", (plan["id"],)
        )).fetchall()
        activities = await (await c.execute(
            "SELECT id, workout_id, local_date, start_time, distance_m, duration_s, "
            "avg_pace_s_per_km, avg_hr, max_hr, hr_drift_pct, verdict_json, "
            "training_effect_aerobic FROM activities ORDER BY start_time"
        )).fetchall()

    week_by_id = {w["id"]: w for w in weeks}
    run_by_workout: dict[int, dict] = {}
    extra_runs: list[dict] = []
    detail_from = (today - timedelta(weeks=DETAILED_WEEKS)).isoformat()
    for a in activities:
        verdict = json.loads(a["verdict_json"]) if a["verdict_json"] else None
        run = {
            "date": a["local_date"] or a["start_time"][:10],
            "distance_km": round(a["distance_m"] / 1000, 2),
            "duration_min": round(a["duration_s"] / 60),
            "avg_pace_per_km": _pace_text(a["avg_pace_s_per_km"]),
            "avg_hr": a["avg_hr"],
            "max_hr": a["max_hr"],
            "hr_drift_pct": a["hr_drift_pct"],
            "aerobic_training_effect": a["training_effect_aerobic"],
            "verdict": verdict["verdict"] if verdict else None,
            "verdict_notes": verdict["messages"] if verdict else [],
        }
        if a["workout_id"] is not None:
            run_by_workout[a["workout_id"]] = run
        elif run["date"] >= detail_from:
            extra_runs.append(run)

    history: list[dict] = []
    older: list[dict] = []
    upcoming: list[dict] = []
    changeable: dict[int, dict] = {}
    for week in weeks:
        rows = [w for w in workouts if w["week_id"] == week["id"]]
        past = [w for w in rows if w["date"] < today.isoformat()]
        if not past:
            continue
        done_km = sum(
            run_by_workout[w["id"]]["distance_km"] if w["id"] in run_by_workout
            else (w["distance_km"] or 0) if w["status"] == "done" else 0
            for w in past
        )
        entry = {
            "week": week["number"],
            "phase": week["phase"],
            "planned_km": week["planned_km"],
            "run_km": round(done_km, 1),
        }
        if week["end_date"] < detail_from:
            entry["sessions_skipped"] = sum(1 for w in past if w["status"] == "skipped")
            older.append(entry)
            continue
        entry["sessions"] = [
            {
                "date": w["date"],
                "kind": w["kind"],
                "planned_km": w["distance_km"],
                "description": w["description"],
                "status": w["status"],
                "run": run_by_workout.get(w["id"]),
            }
            for w in past if w["kind"] != "rest"
        ]
        history.append(entry)

    for w in workouts:
        if w["date"] < today.isoformat():
            continue
        week = week_by_id[w["week_id"]]
        item = {
            "workout_id": w["id"],
            "date": w["date"],
            "weekday": date.fromisoformat(w["date"]).strftime("%A"),
            "week": week["number"],
            "phase": week["phase"],
            "kind": w["kind"],
            "distance_km": w["distance_km"],
            "description": w["description"],
            "structure": json.loads(w["structure_json"]) if w["structure_json"] else None,
        }
        fixed = None
        if w["kind"] == "race":
            fixed = "race day"
        elif w["kind"] == "tuneup_race":
            fixed = "tune-up race"
        elif w["status"] != "planned" or w["id"] in run_by_workout:
            fixed = f"already {w['status']}"
        if fixed:
            item["fixed"] = fixed
        else:
            changeable[w["id"]] = {
                "workout_id": w["id"],
                "week_id": w["week_id"],
                "date": w["date"],
                "week_number": week["number"],
                "kind": w["kind"],
                "distance_km": w["distance_km"],
                "description": w["description"],
            }
        upcoming.append(item)

    document = {
        "today": today.isoformat(),
        "plan": {
            "name": plan["name"],
            "race": plan["race_name"],
            "race_date": plan["race_date"],
            "days_to_race": (date.fromisoformat(plan["race_date"]) - today).days,
            "goal_time": plan["goal_time"],
            "target_race_pace_per_km": plan["target_pace"],
            "vma_kmh": plan["vma_kmh"],
            "hr_max": plan["hr_max"],
            "hr_zones_bpm": json.loads(plan["zones_json"] or "{}"),
            "session_kinds": KINDS,
        },
        "older_weeks": older,
        "recent_weeks": history,
        "runs_outside_the_plan": extra_runs,
        "upcoming": upcoming,
    }
    return {"document": document, "changeable": changeable}


def build_prompt(document: dict, note: str | None, lang: str) -> tuple[str, str]:
    system = SYSTEM.replace("{language}", "French" if lang == "fr" else "English")
    payload = dict(document)
    if note:
        payload["note_from_the_runner"] = note
    return system, json.dumps(payload, ensure_ascii=False)


def clean_answer(answer: dict, changeable: dict[int, dict]) -> tuple[str, list[dict]]:
    """Check the coach's answer against the plan. Returns the summary and the
    changes kept, in date order; a change that names a session it may not
    touch, or that is not a valid session, is dropped. Raises ValueError when
    the answer is not usable at all."""
    summary = answer.get("summary")
    raw = answer.get("changes")
    if not isinstance(summary, str) or not summary.strip() or not isinstance(raw, list):
        raise ValueError("unusable answer")
    kept: dict[int, dict] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        before = changeable.get(item.get("workout_id"))
        kind = item.get("kind")
        description = item.get("description")
        reason = item.get("reason")
        if before is None or before["workout_id"] in kept or kind not in ALLOWED_KINDS:
            continue
        if not isinstance(description, str) or not description.strip():
            continue
        if kind == "rest":
            after = {"kind": "rest", "distance_km": None,
                     "description": description.strip()[:500], "structure": None}
        else:
            distance = item.get("distance_km")
            if not isinstance(distance, int | float) or not 0 < distance <= MAX_SESSION_KM:
                continue
            distance = round(float(distance), 1)
            try:
                structure = build_structure(kind, distance, item.get("steps") or [])
            except (ValueError, ValidationError, TypeError, AttributeError):
                continue
            after = {
                "kind": kind,
                "distance_km": distance,
                "description": description.strip()[:500],
                "structure": structure.model_dump(mode="json"),
            }
        same = (
            after["kind"] == before["kind"]
            and after["distance_km"] == before["distance_km"]
            and after["description"] == before["description"]
        )
        if same:
            continue
        kept[before["workout_id"]] = {
            "workout_id": before["workout_id"],
            "date": before["date"],
            "week_number": before["week_number"],
            "reason": (reason if isinstance(reason, str) else "").strip()[:1000],
            "before": {
                "kind": before["kind"],
                "distance_km": before["distance_km"],
                "description": before["description"],
            },
            "after": after,
        }
    changes = sorted(kept.values(), key=lambda ch: (ch["date"], ch["workout_id"]))
    return summary.strip()[:4000], changes


class StaleProposalError(RuntimeError):
    """The plan changed since the proposal was made."""


async def _refresh_week_km(c, week_ids: set[int]) -> None:
    for week_id in week_ids:
        await c.execute(
            "UPDATE weeks SET planned_km = (SELECT ROUND(COALESCE(SUM(distance_km), 0), 1) "
            "FROM workouts WHERE week_id = ?) WHERE id = ?",
            (week_id, week_id),
        )


async def apply(proposal_id: int, changes: list[dict]) -> None:
    """Write the chosen changes into the plan, keeping what was there so the
    proposal can be undone. All or nothing."""
    snapshot: list[dict] = []
    async with connect() as c:
        week_ids: set[int] = set()
        for ch in changes:
            row = await (await c.execute(
                "SELECT * FROM workouts WHERE id = ?", (ch["workout_id"],)
            )).fetchone()
            linked = await (await c.execute(
                "SELECT 1 FROM activities WHERE workout_id = ? LIMIT 1", (ch["workout_id"],)
            )).fetchone()
            before = ch["before"]
            if (
                row is None or linked is not None or row["status"] != "planned"
                or row["date"] != ch["date"] or row["kind"] != before["kind"]
                or row["distance_km"] != before["distance_km"]
                or row["description"] != before["description"]
            ):
                raise StaleProposalError(str(ch["workout_id"]))
            snapshot.append({
                "workout_id": row["id"],
                "kind": row["kind"],
                "distance_km": row["distance_km"],
                "description": row["description"],
                "structure_json": row["structure_json"],
            })
            after = ch["after"]
            await c.execute(
                "UPDATE workouts SET kind = ?, distance_km = ?, description = ?, "
                "structure_json = ?, modified_at = datetime('now') WHERE id = ?",
                (
                    after["kind"], after["distance_km"], after["description"],
                    json.dumps(after["structure"]) if after["structure"] else None,
                    row["id"],
                ),
            )
            week_ids.add(row["week_id"])
        await _refresh_week_km(c, week_ids)
        await c.execute(
            "UPDATE plan_proposals SET status = 'applied', applied_at = datetime('now'), "
            "applied_json = ?, changes_json = ? WHERE id = ?",
            (json.dumps(snapshot), json.dumps(changes, ensure_ascii=False), proposal_id),
        )
        await c.commit()


async def revert(proposal_id: int, snapshot: list[dict]) -> None:
    """Put back the content of every session an applied proposal changed.
    Statuses and dates are left as they are now."""
    async with connect() as c:
        week_ids: set[int] = set()
        for item in snapshot:
            row = await (await c.execute(
                "SELECT week_id FROM workouts WHERE id = ?", (item["workout_id"],)
            )).fetchone()
            if row is None:
                continue
            await c.execute(
                "UPDATE workouts SET kind = ?, distance_km = ?, description = ?, "
                "structure_json = ?, modified_at = datetime('now') WHERE id = ?",
                (item["kind"], item["distance_km"], item["description"],
                 item["structure_json"], item["workout_id"]),
            )
            week_ids.add(row["week_id"])
        await _refresh_week_km(c, week_ids)
        await c.execute(
            "UPDATE plan_proposals SET status = 'reverted' WHERE id = ?", (proposal_id,)
        )
        await c.commit()
