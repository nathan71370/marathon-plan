import pytest

from app.repositories import pushes as repo


async def _seed_workout(tmp_db, workout_id: int = 1):
    from app.db import connect
    async with connect(tmp_db) as c:
        await c.execute(
            "INSERT INTO plans "
            "(id, name, race_date, race_name, goal_time, target_pace, vma_kmh, hr_max, zones_json) "
            "VALUES (1, 'p', '2026-10-04', 'r', '3h40', '5:10', 15.5, 199, '{}')"
        )
        await c.execute(
            "INSERT INTO weeks (id, plan_id, number, start_date, end_date, phase, planned_km) "
            "VALUES (1, 1, 1, '2026-04-13', '2026-04-19', 'Base', 45)"
        )
        await c.execute(
            "INSERT INTO workouts "
            "(id, week_id, day_of_week, date, original_date, kind, description) "
            "VALUES (?, 1, 2, '2026-04-14', '2026-04-14', 'easy', 'd')",
            (workout_id,),
        )
        await c.commit()


@pytest.mark.asyncio
async def test_upsert_and_list(tmp_db):
    await _seed_workout(tmp_db)
    await repo.upsert(workout_id=1, garmin_workout_id="gw-1",
                      scheduled_date="2026-04-14", content_hash="abc")
    rows = await repo.list_all()
    assert len(rows) == 1
    assert rows[0].workout_id == 1
    assert rows[0].garmin_workout_id == "gw-1"
    assert rows[0].content_hash == "abc"


@pytest.mark.asyncio
async def test_upsert_overwrites_existing(tmp_db):
    await _seed_workout(tmp_db)
    await repo.upsert(1, "gw-1", "2026-04-14", "hash1")
    await repo.upsert(1, "gw-2", "2026-04-15", "hash2")
    rows = await repo.list_all()
    assert len(rows) == 1
    assert rows[0].garmin_workout_id == "gw-2"
    assert rows[0].scheduled_date == "2026-04-15"
    assert rows[0].content_hash == "hash2"


@pytest.mark.asyncio
async def test_delete(tmp_db):
    await _seed_workout(tmp_db)
    await repo.upsert(1, "gw-1", "2026-04-14", "h")
    await repo.delete(workout_id=1)
    assert await repo.list_all() == []


@pytest.mark.asyncio
async def test_get_by_workout_id(tmp_db):
    await _seed_workout(tmp_db)
    assert await repo.get_by_workout_id(1) is None
    await repo.upsert(1, "gw-1", "2026-04-14", "h")
    got = await repo.get_by_workout_id(1)
    assert got is not None
    assert got.garmin_workout_id == "gw-1"


@pytest.mark.asyncio
async def test_sync_status_counts(tmp_db):
    await _seed_workout(tmp_db, 1)
    # empty push table → zeros
    status = await repo.sync_status()
    assert status == {"in_sync": 0, "out_of_sync": 0, "last_sync_at": None}
    await repo.upsert(1, "gw-1", "2026-04-14", "h")
    status = await repo.sync_status()
    assert status["in_sync"] == 1
    assert status["last_sync_at"] is not None


@pytest.mark.asyncio
async def test_delete_all(tmp_db):
    await _seed_workout(tmp_db, 1)
    await _seed_workout_2(tmp_db, 2)
    await repo.upsert(1, "gw-1", "2026-04-14", "h1")
    await repo.upsert(2, "gw-2", "2026-04-15", "h2")
    count = await repo.delete_all()
    assert count == 2
    assert await repo.list_all() == []


async def _seed_workout_2(tmp_db, workout_id: int):
    """Same schema chain but reuses plan/week from the first helper (idempotent)."""
    from app.db import connect
    async with connect(tmp_db) as c:
        await c.execute(
            "INSERT INTO workouts "
            "(id, week_id, day_of_week, date, original_date, kind, description) "
            "VALUES (?, 1, 3, '2026-04-15', '2026-04-15', 'easy', 'd')",
            (workout_id,),
        )
        await c.commit()
