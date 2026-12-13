from datetime import datetime, timezone

import pytest

from app.db import connect
from app.models.activity import Activity, Split, Verdict
from app.repositories import activities as repo


async def _insert_minimal_plan(tmp_db) -> int:
    """Insert a minimal plan+week+workout row set. Returns the workout id."""
    async with connect(tmp_db) as c:
        await c.execute(
            "INSERT INTO plans (id, name, race_date, race_name, goal_time, "
            "target_pace, vma_kmh, hr_max, zones_json) "
            "VALUES (1, 'p', '2026-10-04', 'r', '3h40', '5:10', 15.5, 199, '{}')"
        )
        await c.execute(
            "INSERT INTO weeks (id, plan_id, number, start_date, end_date, "
            "phase, planned_km) "
            "VALUES (1, 1, 1, '2026-04-13', '2026-04-19', 'Base', 45)"
        )
        await c.execute(
            "INSERT INTO workouts (id, week_id, day_of_week, date, "
            "original_date, kind, distance_km, description) "
            "VALUES (1, 1, 2, '2026-04-14', '2026-04-14', 'easy', 10.0, 'd')"
        )
        await c.commit()
    return 1


def _sample(id_: str = "A1", workout_id: int | None = None) -> Activity:
    return Activity(
        id=id_,
        workout_id=workout_id,
        start_time=datetime(2026, 4, 18, 7, 30, tzinfo=timezone.utc),
        type="running",
        distance_m=10500,
        duration_s=3780,
        avg_pace_s_per_km=360,
        avg_hr=148,
        max_hr=172,
        hr_zones={"z1": 30, "z2": 3200, "z3": 550},
        splits=[Split(km=1, pace_s_per_km=355, avg_hr=142)],
        hr_drift_pct=0.031,
        verdict=Verdict(verdict="propre", severity=0, messages=["Pace dans la cible."]),
    )


@pytest.mark.asyncio
async def test_insert_and_get(tmp_db):
    a = _sample()
    await repo.insert(a, raw_fit_blob=b"\x00\x01FIT")
    got = await repo.get(a.id)
    assert got is not None
    assert got.id == "A1"
    assert got.hr_drift_pct == pytest.approx(0.031)
    assert got.verdict and got.verdict.verdict == "propre"
    assert got.hr_zones == {"z1": 30, "z2": 3200, "z3": 550}
    assert got.splits[0].km == 1


@pytest.mark.asyncio
async def test_exists(tmp_db):
    await repo.insert(_sample("A2"))
    assert await repo.exists("A2") is True
    assert await repo.exists("nope") is False


@pytest.mark.asyncio
async def test_list_filtering(tmp_db):
    w_id = await _insert_minimal_plan(tmp_db)
    await repo.insert(_sample("A3", workout_id=w_id))
    await repo.insert(_sample("A4", workout_id=None))
    matched = await repo.list_activities(matched=True)
    assert {a.id for a in matched} == {"A3"}
    unmatched = await repo.list_activities(matched=False)
    assert {a.id for a in unmatched} == {"A4"}


@pytest.mark.asyncio
async def test_list_unmatched_auto_skips_manual_choices(tmp_db):
    await repo.insert(_sample("A5", workout_id=None))
    manual = _sample("A7", workout_id=None)
    manual.match_source = "manual"
    await repo.insert(manual)
    assert [a.id for a in await repo.list_unmatched_auto()] == ["A5"]


@pytest.mark.asyncio
async def test_local_date_is_stored(tmp_db):
    await repo.insert(_sample("A8"))
    got = await repo.get("A8")
    assert got and got.local_date is not None


@pytest.mark.asyncio
async def test_get_raw_fit_blob(tmp_db):
    await repo.insert(_sample("A6"), raw_fit_blob=b"FITBLOB")
    _, blob = await repo.fetch_blob_with_existence("A6")
    assert blob == b"FITBLOB"


@pytest.mark.asyncio
async def test_list_since_filter(tmp_db):
    a1 = _sample("A7")
    a1.start_time = datetime(2026, 4, 10, 7, 0, tzinfo=timezone.utc)
    a2 = _sample("A8")
    a2.start_time = datetime(2026, 4, 18, 7, 0, tzinfo=timezone.utc)
    await repo.insert(a1)
    await repo.insert(a2)
    res = await repo.list_activities(
        since=datetime(2026, 4, 15, tzinfo=timezone.utc)
    )
    assert {a.id for a in res} == {"A8"}


@pytest.mark.asyncio
async def test_insert_is_idempotent_on_duplicate_id(tmp_db):
    a = _sample("DUP")
    await repo.insert(a, raw_fit_blob=b"first")
    # Second insert with the same id: must NOT raise, and must NOT overwrite the original blob
    await repo.insert(a, raw_fit_blob=b"second")
    _, blob = await repo.fetch_blob_with_existence("DUP")
    assert blob == b"first"
