import json

import pytest

from app.db import connect
from app.garmin.workout_builder import content_hash
from app.repositories import pushes as pushes_repo


async def _seed_two_easy(tmp_db):
    async with connect(tmp_db) as c:
        await c.execute(
            "INSERT INTO plans "
            "(id, name, race_date, race_name, goal_time, target_pace, "
            "vma_kmh, hr_max, zones_json) "
            "VALUES (1, 'p', '2026-10-04', 'r', '3h40', '5:10', 15.5, 199, '{}')"
        )
        await c.execute(
            "INSERT INTO weeks "
            "(id, plan_id, number, start_date, end_date, phase, planned_km) "
            "VALUES (1, 1, 1, '2026-04-13', '2026-04-19', 'Base', 45)"
        )
        struct = json.dumps({
            "kind": "easy", "total_distance_km": 10.0,
            "steps": [{"type": "active", "distance_m": 10000,
                       "target": {"kind": "hr_zone", "zone": "Z2"}}],
        })
        await c.execute(
            "INSERT INTO workouts "
            "(id, week_id, day_of_week, date, original_date, kind, "
            "distance_km, description, structure_json) "
            "VALUES (1, 1, 2, '2026-04-14', '2026-04-14', 'easy', "
            "10.0, 'd', ?)",
            (struct,),
        )
        await c.execute(
            "INSERT INTO workouts "
            "(id, week_id, day_of_week, date, original_date, kind, "
            "distance_km, description, structure_json) "
            "VALUES (2, 1, 3, '2026-04-15', '2026-04-15', 'easy', "
            "8.0, 'd', ?)",
            (struct,),
        )
        await c.commit()


async def _seed_one_rest(tmp_db):
    async with connect(tmp_db) as c:
        await c.execute(
            "INSERT INTO plans "
            "(id, name, race_date, race_name, goal_time, target_pace, "
            "vma_kmh, hr_max, zones_json) "
            "VALUES (1, 'p', '2026-10-04', 'r', '3h40', '5:10', 15.5, 199, '{}')"
        )
        await c.execute(
            "INSERT INTO weeks "
            "(id, plan_id, number, start_date, end_date, phase, planned_km) "
            "VALUES (1, 1, 1, '2026-04-13', '2026-04-19', 'Base', 45)"
        )
        await c.execute(
            "INSERT INTO workouts "
            "(id, week_id, day_of_week, date, original_date, kind, description) "
            "VALUES (1, 1, 1, '2026-04-13', '2026-04-13', 'rest', 'd')"
        )
        await c.commit()


@pytest.mark.asyncio
async def test_push_single_workout(client, tmp_db, mock_garmin):
    await _seed_two_easy(tmp_db)
    r = await client.post("/api/workouts/1/push")
    assert r.status_code == 200
    assert r.json()["garmin_workout_id"] == "gw-1"


@pytest.mark.asyncio
async def test_push_rest_workout_fails(client, tmp_db, mock_garmin):
    await _seed_one_rest(tmp_db)
    r = await client.post("/api/workouts/1/push")
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_push_missing_workout_404(client, tmp_db, mock_garmin):
    r = await client.post("/api/workouts/999/push")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_push_returns_409_when_not_authenticated(
    client, tmp_db, tmp_path, monkeypatch,
):
    # Point token_dir at an empty tmp dir so resume_if_possible() returns None
    # even when real dev tokens exist on the developer's filesystem.
    from app.garmin import adapter as garmin_adapter
    monkeypatch.setattr(garmin_adapter.settings, "token_dir", tmp_path / "no_tokens")
    await _seed_two_easy(tmp_db)
    # no mock_garmin → get_adapter raises NotAuthenticatedError
    r = await client.post("/api/workouts/1/push")
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_unsync_plan_deletes_everything(client, tmp_db, mock_garmin):
    await _seed_two_easy(tmp_db)
    await pushes_repo.upsert(1, "gw-1", "2026-04-14", "h1")
    await pushes_repo.upsert(2, "gw-2", "2026-04-15", "h2")
    r = await client.post("/api/garmin/unsync-plan")
    assert r.status_code == 200
    assert r.json() == {"deleted_count": 2}


@pytest.mark.asyncio
async def test_sync_status_all_out_of_sync_when_no_pushes(
    client, tmp_db, mock_garmin,
):
    await _seed_two_easy(tmp_db)
    r = await client.get("/api/garmin/sync-status")
    assert r.status_code == 200
    body = r.json()
    assert body == {"in_sync": 0, "out_of_sync": 2, "last_sync_at": None}


@pytest.mark.asyncio
async def test_sync_status_with_drift(client, tmp_db, mock_garmin):
    from app.repositories import workouts as workouts_repo
    await _seed_two_easy(tmp_db)
    w1 = await workouts_repo.get_by_id(1)
    await pushes_repo.upsert(1, "gw-1", "2026-04-14", content_hash(w1))  # in sync
    await pushes_repo.upsert(2, "gw-2", "2026-04-15", "stalehash")       # drift
    r = await client.get("/api/garmin/sync-status")
    body = r.json()
    assert body["in_sync"] == 1
    assert body["out_of_sync"] == 1
    assert body["last_sync_at"] is not None


@pytest.mark.asyncio
async def test_sync_plan_stream_emits_events(client, tmp_db, mock_garmin):
    await _seed_two_easy(tmp_db)

    start = await client.post("/api/garmin/sync-plan", json={"dry_run": False})
    assert start.status_code == 202
    job_id = start.json()["job_id"]

    # Read the SSE stream
    collected: list[str] = []
    async with client.stream(
        "GET", f"/api/garmin/sync-plan/stream?job_id={job_id}"
    ) as resp:
        assert resp.status_code == 200
        async for line in resp.aiter_lines():
            collected.append(line)
            # stop once we see a done event
            if line.startswith("data:") and '"type": "done"' in line:
                break

    data_lines = [ln for ln in collected if ln.startswith("data:")]
    assert any('"type": "progress"' in ln for ln in data_lines)
    assert any('"type": "done"' in ln for ln in data_lines)


@pytest.mark.asyncio
async def test_sync_plan_stream_unknown_job_404(client, tmp_db, mock_garmin):
    r = await client.get(
        "/api/garmin/sync-plan/stream?job_id=does-not-exist"
    )
    assert r.status_code == 404
