# backend/tests/test_db.py
from app.db import connect, init_db

async def test_init_creates_tables(tmp_db):
    async with connect(tmp_db) as c:
        rows = await (await c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )).fetchall()
    names = [r["name"] for r in rows]
    assert "plans" in names
    assert "weeks" in names
    assert "workouts" in names
    assert "settings" in names
    assert "workout_pushes" in names
    assert "credentials" in names

async def test_init_is_idempotent(tmp_db):
    await init_db(tmp_db)  # second call should not fail
    async with connect(tmp_db) as c:
        rows = await (await c.execute("SELECT count(*) as n FROM plans")).fetchall()
    assert rows[0]["n"] == 0


import pytest

@pytest.mark.asyncio
async def test_workout_pushes_table_exists(tmp_db):
    async with connect(tmp_db) as c:
        row = await (await c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='workout_pushes'"
        )).fetchone()
    assert row is not None


@pytest.mark.asyncio
async def test_credentials_table_exists(tmp_db):
    async with connect(tmp_db) as c:
        row = await (await c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='credentials'"
        )).fetchone()
    assert row is not None


@pytest.mark.asyncio
async def test_workout_pushes_cascade_on_workout_delete(tmp_db):
    async with connect(tmp_db) as c:
        await c.execute("INSERT INTO plans (id, name, race_date, race_name, goal_time, target_pace, vma_kmh, hr_max, zones_json) VALUES (1, 'p', '2026-10-04', 'r', '3h40', '5:10', 15.5, 199, '{}')")
        await c.execute("INSERT INTO weeks (id, plan_id, number, start_date, end_date, phase, planned_km) VALUES (1, 1, 1, '2026-04-13', '2026-04-19', 'Base', 45)")
        await c.execute("INSERT INTO workouts (id, week_id, day_of_week, date, original_date, kind, description) VALUES (1, 1, 2, '2026-04-14', '2026-04-14', 'easy', 'd')")
        await c.execute("INSERT INTO workout_pushes (workout_id, garmin_workout_id, scheduled_date, content_hash) VALUES (1, 'gw-1', '2026-04-14', 'h')")
        await c.execute("DELETE FROM workouts WHERE id = 1")
        await c.commit()
        row = await (await c.execute("SELECT COUNT(*) as n FROM workout_pushes")).fetchone()
    assert row["n"] == 0


@pytest.mark.asyncio
async def test_activities_table_created(tmp_db):
    from app.db import connect
    async with connect(tmp_db) as c:
        rows = await (await c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='activities'"
        )).fetchall()
        assert len(rows) == 1
        cols = await (await c.execute("PRAGMA table_info(activities)")).fetchall()
        names = {r[1] for r in cols}
        assert {"id", "workout_id", "start_time", "distance_m", "duration_s",
                "avg_hr", "hr_drift_pct", "verdict_json", "raw_fit_blob",
                "fetched_at"} <= names


@pytest.mark.asyncio
async def test_polling_interval_default_seeded(tmp_db):
    from app.db import connect
    async with connect(tmp_db) as c:
        row = await (await c.execute(
            "SELECT value FROM settings WHERE key='polling_interval_minutes'"
        )).fetchone()
        assert row is not None
        assert row[0] == "15"


@pytest.mark.asyncio
async def test_last_pull_at_default_seeded(tmp_db):
    from app.db import connect
    async with connect(tmp_db) as c:
        row = await (await c.execute(
            "SELECT value FROM settings WHERE key='last_pull_at'"
        )).fetchone()
        assert row is not None
        assert row[0] == ""


@pytest.mark.asyncio
async def test_push_subscriptions_table_exists(tmp_db):
    from app.db import connect
    async with connect(tmp_db) as c:
        row = await (await c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='push_subscriptions'"
        )).fetchone()
    assert row is not None


@pytest.mark.asyncio
async def test_phase5_settings_seeded(tmp_db):
    from app.db import connect
    async with connect(tmp_db) as c:
        rows = await (await c.execute(
            "SELECT key, value FROM settings WHERE key IN "
            "('morning_recap_time','morning_recap_enabled','morning_recap_days')"
        )).fetchall()
    by_key = {r["key"]: r["value"] for r in rows}
    assert by_key["morning_recap_time"] == "07:00"
    assert by_key["morning_recap_enabled"] == "true"
    assert by_key["morning_recap_days"] == "1,2,3,4,5,6,7"
