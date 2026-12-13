from datetime import date
from pathlib import Path

import pytest

from app.db import connect
from scripts.seed_from_xlsx import seed

FIXTURE = Path(__file__).parent / "fixtures" / "plan_marathon_lyon_final.xlsx"

BODY = {
    "race_name": "Semi de Paris", "race_date": "2027-03-07", "distance_km": 21.1,
    "goal_time_s": 6300, "vma_kmh": None, "pr": {"distance_km": 10, "time_s": 2820},
    "hr_max": 192, "weekly_km": 25, "run_days": [2, 4, 6, 7], "long_run_day": 7, "lang": "fr",
}


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    from app.routers import plan as plan_router
    monkeypatch.setattr(plan_router, "today_local", lambda: date(2026, 12, 13))


async def test_preview_saves_nothing(client):
    r = await client.post("/api/plan/preview", json=BODY)
    assert r.status_code == 200
    draft = r.json()
    assert draft["total_weeks"] == 12 and draft["start_date"] == "2026-12-14"
    assert draft["target_pace"] == "4:59" and draft["vma_estimated"] is True
    assert draft["weeks"][0]["phase"] == "Base" and draft["weeks"][-1]["phase_key"] == "race"
    assert (await client.get("/api/plan")).status_code == 404


async def test_create_then_read_back(client):
    r = await client.post("/api/plan", json=BODY)
    assert r.status_code == 201
    assert r.json() == {"ok": True, "weeks": 12, "workouts": 84}
    plan = (await client.get("/api/plan")).json()
    assert plan["plan"]["race_name"] == "Semi de Paris"
    assert plan["plan"]["goal_time"] == "1:45:00"
    assert plan["plan"]["hr_max"] == 192
    assert len(plan["weeks"]) == 12
    assert plan["stats"]["days_to_race"] == 84
    today = await client.get("/api/plan/today")
    assert today.status_code == 404  # the plan starts tomorrow
    defaults = (await client.get("/api/plan/defaults")).json()
    assert defaults["has_plan"] is True and defaults["hr_max"] == 192


async def test_existing_plan_needs_replace(client, tmp_db):
    await seed(FIXTURE, tmp_db)
    r = await client.post("/api/plan", json=BODY)
    assert r.status_code == 409
    assert r.json()["detail"]["error"]["code"] == "plan_exists"
    assert (await client.get("/api/plan")).json()["plan"]["name"] == "Run In Lyon 2026"

    r = await client.post("/api/plan", json={**BODY, "replace": True})
    assert r.status_code == 201
    plan = (await client.get("/api/plan")).json()
    assert plan["plan"]["race_name"] == "Semi de Paris" and len(plan["weeks"]) == 12
    async with connect() as c:
        assert (await (await c.execute("SELECT COUNT(*) FROM plans")).fetchone())[0] == 1
        assert (await (await c.execute("SELECT COUNT(*) FROM workouts")).fetchone())[0] == 84


async def test_replace_keeps_runs_and_matches_them_again(client, tmp_db):
    await seed(FIXTURE, tmp_db)
    async with connect() as c:
        old = (await (await c.execute(
            "SELECT id FROM workouts WHERE kind != 'rest' LIMIT 1")).fetchone())[0]
        await c.execute(
            "INSERT INTO activities (id, workout_id, start_time, type, distance_m, duration_s, "
            "avg_pace_s_per_km, local_date, match_source) "
            "VALUES ('a1', ?, '2026-05-01T08:00:00', 'running', 8000, 2800, 350, '2026-05-01', 'manual')",
            (old,),
        )
        await c.commit()
    r = await client.post("/api/plan", json={**BODY, "replace": True})
    assert r.status_code == 201
    async with connect() as c:
        row = await (await c.execute(
            "SELECT workout_id, match_source FROM activities WHERE id = 'a1'")).fetchone()
    assert row["workout_id"] is None and row["match_source"] is None


async def test_replace_takes_old_sessions_off_the_watch(client, tmp_db, mock_garmin):
    await seed(FIXTURE, tmp_db)
    async with connect() as c:
        old = (await (await c.execute(
            "SELECT id, date FROM workouts WHERE kind != 'rest' LIMIT 1")).fetchone())
        await c.execute(
            "INSERT INTO workout_pushes (workout_id, garmin_workout_id, scheduled_date, content_hash) "
            "VALUES (?, 'gw-9', ?, 'h')", (old["id"], old["date"]),
        )
        await c.commit()
    r = await client.post("/api/plan", json={**BODY, "replace": True})
    assert r.status_code == 201
    mock_garmin.delete_workout.assert_called_once_with("gw-9")


async def test_errors(client):
    r = await client.post("/api/plan/preview", json={**BODY, "race_date": "2027-01-10"})
    assert r.status_code == 422
    error = r.json()["detail"]["error"]
    assert error["code"] == "race_too_soon" and error["earliest_date"] == "2027-02-01"
    r = await client.post("/api/plan/preview", json={**BODY, "race_date": "2026-12-01"})
    assert r.json()["detail"]["error"]["code"] == "race_in_past"
    r = await client.post("/api/plan/preview", json={**BODY, "long_run_day": 1})
    assert r.json()["detail"]["error"]["code"] == "bad_days"


async def test_defaults_read_recent_runs(client, tmp_db):
    async with connect() as c:
        n = 0
        for week_start in ("2026-11-09", "2026-11-16", "2026-11-23", "2026-11-30"):
            y, m, d = map(int, week_start.split("-"))
            for offset, metres in ((1, 8000), (3, 8000), (6, 14000)):
                day = date(y, m, d).toordinal() + offset
                iso = date.fromordinal(day).isoformat()
                n += 1
                await c.execute(
                    "INSERT INTO activities (id, start_time, type, distance_m, duration_s, "
                    "avg_pace_s_per_km, local_date) VALUES (?, ?, 'running', ?, 3000, 350, ?)",
                    (f"a{n}", f"{iso}T08:00:00", metres, iso),
                )
        await c.commit()
    d = (await client.get("/api/plan/defaults")).json()
    assert d == {"has_plan": False, "hr_max": None, "vma_kmh": None, "weekly_km": 30,
                 "run_days": [2, 4, 7], "long_run_day": 7}
