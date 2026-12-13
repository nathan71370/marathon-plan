from datetime import datetime, timezone

import pytest

from app.models.activity import Activity
from app.repositories import activities as repo


@pytest.mark.asyncio
async def test_hr_zones_plan_roundtrip(tmp_db):
    a = Activity(
        id="42",
        start_time=datetime(2026, 4, 18, 6, 0, 0, tzinfo=timezone.utc),
        type="running",
        distance_m=10000,
        duration_s=3000,
        avg_pace_s_per_km=300,
        avg_hr=150,
        hr_zones={"z1": 100, "z2": 1000},
        hr_zones_plan={"z1": 50, "z2": 2000, "z3": 950},
    )
    await repo.insert(a)
    got = await repo.get("42")
    assert got is not None
    assert got.hr_zones_plan == {"z1": 50, "z2": 2000, "z3": 950}


@pytest.mark.asyncio
async def test_hr_zones_plan_update(tmp_db):
    a = Activity(
        id="43",
        start_time=datetime(2026, 4, 18, 6, 0, 0, tzinfo=timezone.utc),
        type="running",
        distance_m=5000,
        duration_s=1500,
        avg_pace_s_per_km=300,
    )
    await repo.insert(a)
    await repo.update_hr_zones_plan("43", {"z2": 1500})
    got = await repo.get("43")
    assert got.hr_zones_plan == {"z2": 1500}


@pytest.mark.asyncio
async def test_iter_activities_with_blob(tmp_db):
    a = Activity(
        id="44",
        start_time=datetime(2026, 4, 18, 6, 0, 0, tzinfo=timezone.utc),
        type="running",
        distance_m=5000, duration_s=1500, avg_pace_s_per_km=300,
    )
    b = Activity(
        id="45",
        start_time=datetime(2026, 4, 18, 6, 0, 0, tzinfo=timezone.utc),
        type="running",
        distance_m=5000, duration_s=1500, avg_pace_s_per_km=300,
    )
    await repo.insert(a, raw_fit_blob=b"fit-bytes-44")
    await repo.insert(b, raw_fit_blob=None)

    rows = await repo.iter_activities_with_blob()
    ids = {rid for rid, _ in rows}
    assert "44" in ids
    assert "45" not in ids
