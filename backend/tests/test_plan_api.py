# backend/tests/test_plan_api.py
from pathlib import Path
from scripts.seed_from_xlsx import seed

FIXTURE = Path(__file__).parent / "fixtures" / "plan_marathon_lyon_final.xlsx"

async def test_get_full_plan(client, tmp_db):
    await seed(FIXTURE, tmp_db)
    r = await client.get("/api/plan")
    assert r.status_code == 200
    data = r.json()
    assert data["plan"]["name"] == "Run In Lyon 2026"
    assert data["plan"]["race_date"] == "2026-10-04"
    assert len(data["weeks"]) == 25
    assert len(data["weeks"][0]["workouts"]) == 7
    assert isinstance(data["stats"]["days_to_race"], int)

async def test_get_today_returns_week_1(client, tmp_db, monkeypatch):
    await seed(FIXTURE, tmp_db)
    from app.routers import plan as plan_router
    from datetime import date
    monkeypatch.setattr(plan_router, "today_local", lambda: date(2026, 4, 16))
    r = await client.get("/api/plan/today")
    assert r.status_code == 200
    d = r.json()
    assert d["week"]["number"] == 1
    assert d["today"] is not None
    assert d["today"]["kind"] == "rest"  # Thursday 16 April is a rest day in the plan
    assert d["next_workout"] is not None  # should be Friday's long run

async def test_today_404_when_not_seeded(client):
    r = await client.get("/api/plan/today")
    assert r.status_code == 404
