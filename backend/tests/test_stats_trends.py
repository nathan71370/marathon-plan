import pytest
from httpx import ASGITransport, AsyncClient

from app.db import connect, init_db


async def _seed(tmp_path):
    async with connect() as c:
        await c.execute(
            "INSERT INTO plans(id,name,race_date,race_name,goal_time,target_pace,"
            "vma_kmh,hr_max,zones_json) VALUES (1,'p','2026-10-04','r','3h40','5:10/km',18.0,190,'{}')"
        )
        for i in range(1, 4):
            await c.execute(
                "INSERT INTO weeks(id,plan_id,number,start_date,end_date,phase,planned_km) "
                "VALUES (?, 1, ?, ?, ?, 'Base', 40)",
                (i, i, f"2026-04-0{i}", f"2026-04-0{i+6}"),
            )
        await c.execute(
            "INSERT INTO workouts(id,week_id,day_of_week,date,original_date,kind,"
            "distance_km,description,status) VALUES "
            "(200,1,1,'2026-04-01','2026-04-01','easy',8,'easy','done')"
        )
        await c.execute(
            "INSERT INTO activities(id,workout_id,start_time,type,distance_m,duration_s,"
            "avg_pace_s_per_km,avg_hr,hr_drift_pct) VALUES "
            "('e1',200,'2026-04-01T08:00:00','running',8000,2720,340,135,2.5), "
            "('e2',200,'2026-04-08T08:00:00','running',8200,2790,340,133,1.9)"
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
async def test_trends_shape(client):
    r = await client.get("/api/stats/trends")
    assert r.status_code == 200
    data = r.json()
    assert "cardiac_drift_trend" in data
    assert "easy_pace_trend" in data
    assert "weekly_volume_trend" in data
    assert len(data["cardiac_drift_trend"]) == 2
    assert data["cardiac_drift_trend"][0]["date"] == "2026-04-01"
    assert data["cardiac_drift_trend"][0]["value"] == 2.5
    assert len(data["easy_pace_trend"]) == 2
    assert data["easy_pace_trend"][0]["value"] == 340
