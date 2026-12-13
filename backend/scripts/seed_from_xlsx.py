# backend/scripts/seed_from_xlsx.py
"""
Seed script: reads a plan kept in a spreadsheet (the layout of the test fixture,
session texts in French) and fills the database. Replaces whatever plan is there.

Usage:
    uv run python scripts/seed_from_xlsx.py [path/to/plan.xlsx]
"""
from __future__ import annotations
import argparse
import asyncio
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).parent.parent))  # pour l'import app.*
from app.db import init_db, connect
from app.models.workout_structure import WorkoutStructure
from app.util.dates import compute_week_bounds, workout_date

RACE_DATE = date(2026, 10, 4)
TOTAL_WEEKS = 25

DAY_COLUMNS = {
    1: "Lundi", 2: "Mardi", 3: "Mercredi", 4: "Jeudi",
    5: "Vendredi", 6: "Samedi", 7: "Dimanche",
}

ZONES_DEFAULT = {
    "Z1": {"bpm": [0, 119]},
    "Z2": {"bpm": [119, 149], "pace": ["5:40", "6:10"]},
    "Z3": {"bpm": [149, 169], "pace": ["5:00", "5:20"]},
    "Z4": {"bpm": [169, 179], "pace": ["4:25", "4:40"]},
    "Z5": {"bpm": [179, 199], "pace": ["3:52", "4:18"]},
}


def parse_workout_description(text: str) -> tuple[str, float | None, dict | None]:
    """
    Returns (kind, distance_km, structure_dict).
    structure is None for rest days.
    Regex heuristics: odd cases leave a warning and are to be reviewed by hand.
    """
    t = (text or "").strip()
    if not t or t.lower().startswith("repos"):
        return "rest", None, None

    # Total distance first: "10 km", "19 km", "42.2 km"
    m_dist = re.search(r"(\d+[.,]?\d*)\s*km", t)
    distance_km = float(m_dist.group(1).replace(",", ".")) if m_dist else None

    lower = t.lower()

    if "intervals" in lower or "x800" in lower or "x1000" in lower or "x1600" in lower or "x200m" in lower:
        kind = "intervals"
    elif re.search(r"\d+x\d+m", lower):
        kind = "intervals"
    elif "tempo" in lower:
        kind = "tempo"
    elif "long run" in lower or "spécifique marathon" in lower:
        kind = "race_specific" if "spécifique" in lower else "long_run"
    elif "marathon" in lower and "run in lyon" in lower:
        kind = "race"
    elif "footing" in lower:
        kind = "footing_souple"
    elif "easy" in lower:
        kind = "easy"
    else:
        kind = "easy"

    structure = _build_structure(kind, distance_km, t)
    return kind, distance_km, structure


def _build_structure(kind: str, distance_km: float | None, text: str) -> dict | None:
    """
    Builds the WorkoutStructure JSON, best effort.
    Unmatched texts become a single 'active' step over the whole distance,
    target hr_zone Z2, with a warning on stderr.
    """
    if distance_km is None:
        return None

    total_m = int(distance_km * 1000)

    # Intervals "6x800m à 4:18/km" or "5x1000m à 4:18/km récup 2min"
    m_int = re.search(
        r"(\d+)\s*x\s*(\d+)\s*m?\s*à?\s*(\d+):(\d{2})/km.*?récup\s*(\d+)\s*min",
        text, re.IGNORECASE | re.DOTALL,
    )
    if m_int and kind == "intervals":
        reps, dist_m, mm, ss, rec_min = m_int.groups()
        warmup_km = 2.5 if "Échauff 2.5" in text else 2.0
        cooldown_km = 2.0
        active_m = int(dist_m)
        pace = f"{int(mm)}:{ss.zfill(2)}"
        return {
            "kind": "intervals",
            "total_distance_km": distance_km,
            "steps": [
                {"type": "warmup", "distance_m": int(warmup_km * 1000),
                 "target": {"kind": "hr_zone", "zone": "Z2"}},
                {"type": "interval_set", "reps": int(reps), "children": [
                    {"type": "active", "distance_m": active_m,
                     "target": {"kind": "pace", "value": pace}},
                    {"type": "recovery", "duration_s": int(rec_min) * 60,
                     "target": {"kind": "effort", "label": "souple"}},
                ]},
                {"type": "cooldown", "distance_m": int(cooldown_km * 1000),
                 "target": {"kind": "hr_zone", "zone": "Z2"}},
            ],
        }

    # Tempo "20min tempo à 5:10/km" or "25min tempo à 5:10/km"
    m_tempo = re.search(r"(\d+)\s*min\s*tempo\s*(?:léger\s*)?à?\s*(\d+):(\d{2})/km", text, re.IGNORECASE)
    if m_tempo and kind == "tempo":
        min_t, mm, ss = m_tempo.groups()
        warmup_km = 2.0
        cooldown_km = 2.0
        pace = f"{int(mm)}:{ss.zfill(2)}"
        return {
            "kind": "tempo",
            "total_distance_km": distance_km,
            "steps": [
                {"type": "warmup", "distance_m": int(warmup_km * 1000),
                 "target": {"kind": "hr_zone", "zone": "Z2"}},
                {"type": "active", "duration_s": int(min_t) * 60,
                 "target": {"kind": "pace", "value": pace}},
                {"type": "cooldown", "distance_m": int(cooldown_km * 1000),
                 "target": {"kind": "hr_zone", "zone": "Z2"}},
            ],
        }

    # Long run with a faster finish: "25km Z2 + derniers 5km à 5:10-5:20/km"
    m_lrprog = re.search(
        r"(\d+)\s*km\s*Z2.*?(\d+)\s*km\s*à\s*(\d+):(\d{2})[-–](\d+):(\d{2})/km",
        text, re.IGNORECASE | re.DOTALL,
    )
    if m_lrprog and kind in ("long_run", "race_specific"):
        z2_km, fast_km, mm1, ss1, mm2, ss2 = m_lrprog.groups()
        return {
            "kind": kind,
            "total_distance_km": distance_km,
            "steps": [
                {"type": "active", "distance_m": int(z2_km) * 1000,
                 "target": {"kind": "hr_zone", "zone": "Z2"}},
                {"type": "active", "distance_m": int(fast_km) * 1000,
                 "target": {"kind": "pace_range",
                            "min": f"{int(mm1)}:{ss1.zfill(2)}",
                            "max": f"{int(mm2)}:{ss2.zfill(2)}"}},
            ],
        }

    # Long Run simple / Easy simple
    if kind in ("easy", "long_run", "footing_souple"):
        return {
            "kind": kind,
            "total_distance_km": distance_km,
            "steps": [
                {"type": "active", "distance_m": total_m,
                 "target": {"kind": "hr_zone", "zone": "Z2"}},
            ],
        }

    # Race
    if kind == "race":
        return {
            "kind": "race",
            "total_distance_km": 42.2,
            "steps": [
                {"type": "active", "distance_m": 42200,
                 "target": {"kind": "pace_range", "min": "5:10", "max": "5:20"}},
            ],
        }

    # Fallback + warning
    print(f"[WARN] parse fallback pour : {text[:60]!r}", file=sys.stderr)
    return {
        "kind": kind,
        "total_distance_km": distance_km,
        "steps": [
            {"type": "active", "distance_m": total_m,
             "target": {"kind": "hr_zone", "zone": "Z2"}},
        ],
    }


def extract_plan_data(xlsx_path: Path) -> dict[str, Any]:
    wb = load_workbook(xlsx_path, data_only=True)
    sheet = wb["Plan Marathon Lyon"]

    header = [c.value for c in sheet[1]]
    weeks = []
    rows = list(sheet.iter_rows(values_only=True))[1:]  # skip header
    for row in rows:
        if row[0] is None:
            continue
        weeks.append({
            "number": int(row[0]),
            "phase": row[2],
            "day_texts": {i: row[3 + i - 1] for i in range(1, 8)},
            "planned_km": float(row[10]) if row[10] is not None else 0.0,
            "notes": row[11],
        })
    return {"weeks": weeks}


async def seed(xlsx_path: Path, db_path: Path | None = None) -> dict[str, int]:
    await init_db(db_path)
    data = extract_plan_data(xlsx_path)

    async with connect(db_path) as conn:
        # wipe previous seed (idempotent)
        await conn.execute("DELETE FROM workouts")
        await conn.execute("DELETE FROM weeks")
        await conn.execute("DELETE FROM plans")

        # plan
        await conn.execute(
            "INSERT INTO plans (id, name, race_date, race_name, goal_time, target_pace, "
            "vma_kmh, hr_max, zones_json) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("Run In Lyon 2026", RACE_DATE.isoformat(), "Run In Lyon",
             "3h40-3h50", "5:10/km", 15.5, 199, json.dumps(ZONES_DEFAULT)),
        )

        warning_count = 0
        workout_count = 0

        for week_data in data["weeks"]:
            wn = week_data["number"]
            start, end = compute_week_bounds(RACE_DATE, TOTAL_WEEKS, wn)
            cur = await conn.execute(
                "INSERT INTO weeks (plan_id, number, start_date, end_date, phase, planned_km, notes) "
                "VALUES (1, ?, ?, ?, ?, ?, ?)",
                (wn, start.isoformat(), end.isoformat(),
                 week_data["phase"], week_data["planned_km"], week_data["notes"]),
            )
            week_id = cur.lastrowid

            for dow in range(1, 8):
                text = (week_data["day_texts"][dow] or "").strip()
                kind, dist_km, structure = parse_workout_description(text)
                if structure is not None:
                    try:
                        WorkoutStructure.model_validate(structure)
                    except Exception as e:
                        print(f"[WARN] S{wn:02d} {DAY_COLUMNS[dow]}: {e}", file=sys.stderr)
                        warning_count += 1
                        structure = None
                d = workout_date(start, dow)
                await conn.execute(
                    "INSERT INTO workouts (week_id, day_of_week, date, original_date, "
                    "kind, distance_km, description, structure_json, status) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'planned')",
                    (week_id, dow, d.isoformat(), d.isoformat(),
                     kind, dist_km, text or "Repos",
                     json.dumps(structure) if structure else None),
                )
                workout_count += 1

        await conn.commit()

    return {"weeks": TOTAL_WEEKS, "workouts": workout_count, "warnings": warning_count}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "xlsx", nargs="?",
        default=str(Path.home() / "Downloads" / "plan_marathon_lyon_final.xlsx"),
    )
    args = parser.parse_args()
    result = asyncio.run(seed(Path(args.xlsx)))
    print(f"Seeded {result['workouts']} workouts across {result['weeks']} weeks. "
          f"{result['warnings']} warnings.")


if __name__ == "__main__":
    main()
