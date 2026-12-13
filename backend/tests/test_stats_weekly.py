import pytest
from httpx import ASGITransport, AsyncClient

from app.db import connect, init_db


async def _seed_plan(tmp_db):
    async with connect() as c:
        await c.execute(
            "INSERT INTO plans(id,name,race_date,race_name,goal_time,target_pace,"
            "vma_kmh,hr_max,zones_json) VALUES (1,'p','2026-10-04','r','3h40','5:10/km',18.0,190,'{}')"
        )
        for i, phase, km in [(1, "Base", 40), (2, "Base", 45), (3, "Montée", 55)]:
            await c.execute(
                "INSERT INTO weeks(id,plan_id,number,start_date,end_date,phase,planned_km) "
                "VALUES (?, 1, ?, ?, ?, ?, ?)",
                (i, i, f"2026-04-0{i}", f"2026-04-0{i+6}", phase, km),
            )
        await c.execute(
            "INSERT INTO workouts(id,week_id,day_of_week,date,original_date,kind,"
            "distance_km,description,status) VALUES "
            "(100,1,1,'2026-04-01','2026-04-01','long_run',10,'x','done')"
        )
        await c.execute(
            "INSERT INTO activities(id,workout_id,start_time,type,distance_m,duration_s,"
            "avg_pace_s_per_km,avg_hr,hr_zones_json) "
            "VALUES ('a1',100,'2026-04-01T08:00:00','running',10500,3360,320,140,"
            "'{\"z1\":300,\"z2\":2700,\"z3\":360}')"
        )
        await c.commit()


@pytest.fixture
async def client(tmp_path, monkeypatch):
    from app.settings import settings as s
    monkeypatch.setattr(s, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(s, "encryption_key", "7tLKEI6iOe2RtG6yV5NrSujMvpXCvxhU0Q3QMzfFVYw=")
    monkeypatch.setattr(s, "auth_token", "")
    monkeypatch.setattr(s, "scheduler_enabled", False)

    await init_db()
    await _seed_plan(tmp_path)
    from app.main import create_app
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as c:
        async with app.router.lifespan_context(app):
            yield c


@pytest.mark.asyncio
async def test_stats_weekly_returns_planned_and_actual(client):
    r = await client.get("/api/stats/weekly?weeks=8")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list)
    assert data[0]["week_number"] >= data[-1]["week_number"]
    week1 = next(x for x in data if x["week_number"] == 1)
    assert week1["km_planned"] == 40
    assert week1["km_actual"] == pytest.approx(10.5, abs=0.01)
    assert week1["avg_hr"] == 140
    assert week1["avg_pace_s_per_km"] == 320
    assert week1["z2_pct"] == pytest.approx(2700 / 3360 * 100, abs=0.5)


@pytest.mark.asyncio
async def test_stats_weekly_weeks_param_bounds(client):
    r = await client.get("/api/stats/weekly?weeks=2")
    data = r.json()
    assert len(data) <= 2
    r2 = await client.get("/api/stats/weekly")
    data2 = r2.json()
    assert len(data2) <= 8


@pytest.mark.asyncio
async def test_stats_weekly_rejects_bad_param(client):
    r = await client.get("/api/stats/weekly?weeks=0")
    assert r.status_code == 422
    r2 = await client.get("/api/stats/weekly?weeks=100")
    assert r2.status_code == 422
