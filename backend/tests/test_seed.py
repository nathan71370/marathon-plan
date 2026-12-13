# backend/tests/test_seed.py
import json
from datetime import date
from pathlib import Path
from app.db import connect
from scripts.seed_from_xlsx import (
    seed, parse_workout_description,
)

FIXTURE = Path(__file__).parent / "fixtures" / "plan_marathon_lyon_final.xlsx"


def test_parses_rest():
    kind, dist, struct = parse_workout_description("Repos")
    assert kind == "rest"
    assert dist is None
    assert struct is None


def test_parses_easy_z2():
    kind, dist, struct = parse_workout_description("10 km\nEasy Z2\n5:40-6:00/km")
    assert kind == "easy"
    assert dist == 10.0
    assert struct["steps"][0]["distance_m"] == 10000


def test_parses_intervals_6x800():
    text = "9 km total\nÉchauff 2.5km\n6x800m à 4:18/km\nrécup 2min\nRetour calme 2km"
    kind, dist, struct = parse_workout_description(text)
    assert kind == "intervals"
    assert dist == 9.0
    assert len(struct["steps"]) == 3
    assert struct["steps"][1]["type"] == "interval_set"
    assert struct["steps"][1]["reps"] == 6
    assert struct["steps"][1]["children"][0]["distance_m"] == 800
    assert struct["steps"][1]["children"][0]["target"]["value"] == "4:18"
    assert struct["steps"][1]["children"][1]["duration_s"] == 120


def test_parses_tempo():
    kind, dist, struct = parse_workout_description(
        "9 km total\nÉchauff 2km\n25min tempo\nà 5:10/km\nRetour calme 2km"
    )
    assert kind == "tempo"
    assert struct["steps"][1]["duration_s"] == 1500
    assert struct["steps"][1]["target"]["value"] == "5:10"


def test_parses_long_run_progression():
    kind, dist, struct = parse_workout_description(
        "30 km\nLong Run\n25km Z2 +\nderniers 5km\nà 5:10-5:20/km"
    )
    assert kind == "long_run"
    assert struct["total_distance_km"] == 30.0
    assert struct["steps"][0]["distance_m"] == 25000
    assert struct["steps"][1]["target"]["kind"] == "pace_range"


async def test_seed_full_xlsx(tmp_db):
    result = await seed(FIXTURE, tmp_db)
    assert result["weeks"] == 25
    assert result["workouts"] == 175

    async with connect(tmp_db) as c:
        rows = await (await c.execute("SELECT count(*) as n FROM weeks")).fetchall()
        assert rows[0]["n"] == 25
        rows = await (await c.execute("SELECT count(*) as n FROM workouts WHERE kind='rest'")).fetchall()
        # 7 jours x 25 semaines, dont beaucoup de Repos (lundi off, mardi off parfois, etc.)
        # just check it is > 0 and < total
        assert 0 < rows[0]["n"] < 175


async def test_seed_week_1_dates(tmp_db):
    await seed(FIXTURE, tmp_db)
    async with connect(tmp_db) as c:
        rows = await (await c.execute(
            "SELECT start_date, end_date FROM weeks WHERE number = 1"
        )).fetchall()
    assert rows[0]["start_date"] == "2026-04-13"
    assert rows[0]["end_date"] == "2026-04-19"


async def test_seed_is_idempotent(tmp_db):
    r1 = await seed(FIXTURE, tmp_db)
    r2 = await seed(FIXTURE, tmp_db)
    assert r1 == r2
    async with connect(tmp_db) as c:
        rows = await (await c.execute("SELECT count(*) as n FROM workouts")).fetchall()
    assert rows[0]["n"] == 175
