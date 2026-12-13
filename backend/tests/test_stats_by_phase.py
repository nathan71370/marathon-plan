import pytest
from httpx import ASGITransport, AsyncClient

from app.db import connect, init_db


async def _seed(tmp_path):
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
            "(1,1,1,'2026-04-01','2026-04-01','easy',10,'e','done'),"
            "(2,3,1,'2026-04-03','2026-04-03','tempo',12,'t','done')"
        )
        await c.execute(
            "INSERT INTO activities(id,workout_id,start_time,type,distance_m,duration_s,"
            "avg_pace_s_per_km,avg_hr,hr_zones_json) VALUES "
            "('a1',1,'2026-04-01T08:00:00','running',10000,3300,330,140,"
            "'{\"z2\": 3000, \"z3\": 300}'), "
            "('a2',2,'2026-04-03T08:00:00','running',12000,3600,300,165,"
            "'{\"z2\": 1800, \"z3\": 1200, \"z4\": 600}')"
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
    await _seed(tmp_path)
    from app.main import create_app
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as c:
        async with app.router.lifespan_context(app):
            yield c


@pytest.mark.asyncio
async def test_by_phase_groups_weeks(client):
    r = await client.get("/api/stats/by-phase")
    assert r.status_code == 200
    data = r.json()
    base = next(x for x in data if x["phase"] == "Base")
    montee = next(x for x in data if x["phase"] == "Montée")
    assert base["weeks_count"] == 2
    assert base["km_planned_total"] == 85
    assert base["km_actual_total"] == 10.0
    assert montee["weeks_count"] == 1
    assert montee["km_actual_total"] == 12.0
    assert base["z2_pct"] == pytest.approx(3000 / 3300 * 100, abs=0.5)
    assert montee["z3plus_pct"] == pytest.approx(50.0, abs=0.5)
