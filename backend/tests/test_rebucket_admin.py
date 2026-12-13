import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.db import connect
from app.models.activity import Activity
from app.repositories import activities as repo


async def _seed_plan(tmp_db) -> None:
    zones = {
        "z1": {"bpm": [0, 119]},
        "z2": {"bpm": [119, 149]},
        "z3": {"bpm": [149, 169]},
        "z4": {"bpm": [169, 184]},
        "z5": {"bpm": [184, 199]},
    }
    async with connect(tmp_db) as c:
        await c.execute(
            "INSERT INTO plans (id, name, race_date, race_name, goal_time, "
            "target_pace, vma_kmh, hr_max, zones_json) "
            "VALUES (1, 'p', '2026-10-04', 'r', '3h40', '5:10', 15.5, 199, ?)",
            (json.dumps(zones),),
        )
        await c.commit()


@pytest.mark.asyncio
async def test_rebucket_updates_hr_zones_plan(client, tmp_db):
    await _seed_plan(tmp_db)

    blob = (Path(__file__).parent / "fixtures" / "tiny.fit").read_bytes()
    await repo.insert(
        Activity(
            id="rb1",
            start_time=datetime(2026, 4, 18, 6, 0, 0, tzinfo=timezone.utc),
            type="running",
            distance_m=10000,
            duration_s=3600,
            avg_pace_s_per_km=360,
        ),
        raw_fit_blob=blob,
    )

    r = await client.post("/api/admin/rebucket-zones")
    assert r.status_code == 200
    body = r.json()
    assert body["processed"] == 1
    assert body["updated"] == 1
    assert body["skipped_no_blob"] == 0
    assert body["failed_parse"] == 0

    got = await repo.get("rb1")
    assert got is not None
    assert got.hr_zones_plan.get("z2", 0) > 0


@pytest.mark.asyncio
async def test_rebucket_idempotent(client, tmp_db):
    await _seed_plan(tmp_db)
    blob = (Path(__file__).parent / "fixtures" / "tiny.fit").read_bytes()
    await repo.insert(
        Activity(
            id="rb2",
            start_time=datetime(2026, 4, 18, 6, 0, 0, tzinfo=timezone.utc),
            type="running", distance_m=5000, duration_s=1800, avg_pace_s_per_km=360,
        ),
        raw_fit_blob=blob,
    )
    r1 = await client.post("/api/admin/rebucket-zones")
    r2 = await client.post("/api/admin/rebucket-zones")
    assert r1.status_code == 200
    assert r2.status_code == 200
    # Second run: same count, still all updated (bucket re-computed and re-written).
    assert r2.json()["processed"] == 1
    assert r2.json()["updated"] == 1


@pytest.mark.asyncio
async def test_rebucket_skips_activities_without_blob(client, tmp_db):
    await _seed_plan(tmp_db)

    # Activity WITH blob
    blob = (Path(__file__).parent / "fixtures" / "tiny.fit").read_bytes()
    await repo.insert(
        Activity(
            id="with", start_time=datetime(2026, 4, 18, tzinfo=timezone.utc),
            type="running", distance_m=5000, duration_s=1500, avg_pace_s_per_km=300,
        ),
        raw_fit_blob=blob,
    )
    # Activity WITHOUT blob
    await repo.insert(
        Activity(
            id="without", start_time=datetime(2026, 4, 19, tzinfo=timezone.utc),
            type="running", distance_m=5000, duration_s=1500, avg_pace_s_per_km=300,
        ),
        raw_fit_blob=None,
    )

    r = await client.post("/api/admin/rebucket-zones")
    body = r.json()
    # Only the WITH-blob activity is returned by iter_activities_with_blob
    assert body["processed"] == 1
    assert body["updated"] == 1


@pytest.mark.asyncio
async def test_rebucket_counts_unparseable_blobs(client, tmp_db):
    await _seed_plan(tmp_db)
    await repo.insert(
        Activity(
            id="bad", start_time=datetime(2026, 4, 18, tzinfo=timezone.utc),
            type="running", distance_m=5000, duration_s=1500, avg_pace_s_per_km=300,
        ),
        raw_fit_blob=b"garbage not a fit",
    )
    r = await client.post("/api/admin/rebucket-zones")
    body = r.json()
    assert body["processed"] == 1
    assert body["updated"] == 0
    assert body["failed_parse"] == 1
