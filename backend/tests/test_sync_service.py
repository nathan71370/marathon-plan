"""Sync service tests — all dry-run against a MagicMock adapter."""
import json

import pytest

from app.db import connect
from app.garmin import sync
from app.garmin.workout_builder import content_hash
from app.repositories import pushes as pushes_repo
from app.repositories import workouts as workouts_repo


async def _seed(tmp_db, workouts_spec: list[dict]) -> None:
    """workouts_spec: [{'id', 'dow', 'date', 'kind', 'km' (optional), 'struct' (optional)}]"""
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
        for w in workouts_spec:
            struct_json = json.dumps(w["struct"]) if w.get("struct") else None
            await c.execute(
                "INSERT INTO workouts "
                "(id, week_id, day_of_week, date, original_date, kind, "
                "distance_km, description, structure_json) "
                "VALUES (?, 1, ?, ?, ?, ?, ?, 'd', ?)",
                (w["id"], w["dow"], w["date"], w["date"], w["kind"],
                 w.get("km"), struct_json),
            )
        await c.commit()


def _struct(km: float = 10.0) -> dict:
    return {"kind": "easy", "total_distance_km": km, "steps": [
        {"type": "active", "distance_m": int(km * 1000),
         "target": {"kind": "hr_zone", "zone": "Z2"}},
    ]}


@pytest.mark.asyncio
async def test_diff_creates_for_new_workouts(tmp_db, mock_garmin):
    await _seed(tmp_db, [
        {"id": 1, "dow": 2, "date": "2026-04-14", "kind": "easy",
         "km": 10.0, "struct": _struct()},
        {"id": 2, "dow": 3, "date": "2026-04-15", "kind": "easy",
         "km": 8.0, "struct": _struct(8.0)},
    ])
    events = []
    summary = await sync.run_sync(on_event=events.append, sleep_between=0)
    assert summary == {"created": 2, "updated": 0, "deleted": 0, "skipped": 0}
    assert mock_garmin.create_workout.call_count == 2
    assert mock_garmin.schedule_workout.call_count == 2
    pushes = await pushes_repo.list_all()
    assert len(pushes) == 2


@pytest.mark.asyncio
async def test_diff_skips_unchanged(tmp_db, mock_garmin):
    await _seed(tmp_db, [
        {"id": 1, "dow": 2, "date": "2026-04-14", "kind": "easy",
         "km": 10.0, "struct": _struct()},
    ])
    w = await workouts_repo.get_by_id(1)
    await pushes_repo.upsert(1, "gw-99", "2026-04-14", content_hash(w))

    summary = await sync.run_sync(on_event=lambda e: None, sleep_between=0)
    assert summary == {"created": 0, "updated": 0, "deleted": 0, "skipped": 1}
    mock_garmin.create_workout.assert_not_called()


@pytest.mark.asyncio
async def test_diff_updates_when_hash_changes(tmp_db, mock_garmin):
    await _seed(tmp_db, [
        {"id": 1, "dow": 2, "date": "2026-04-14", "kind": "easy",
         "km": 10.0, "struct": _struct()},
    ])
    await pushes_repo.upsert(1, "gw-old", "2026-04-14", "stalehash")

    summary = await sync.run_sync(on_event=lambda e: None, sleep_between=0)
    assert summary["updated"] == 1
    mock_garmin.delete_workout.assert_called_once_with("gw-old")
    assert mock_garmin.create_workout.call_count == 1


@pytest.mark.asyncio
async def test_diff_deletes_rest_day_pushes(tmp_db, mock_garmin):
    await _seed(tmp_db, [
        {"id": 1, "dow": 1, "date": "2026-04-13", "kind": "rest",
         "km": None, "struct": None},
    ])
    # Rest workouts are skipped by the non-rest SELECT, so their pushes
    # (if any exist) look like orphans to the sync → deleted.
    await pushes_repo.upsert(1, "gw-stale", "2026-04-13", "h")

    summary = await sync.run_sync(on_event=lambda e: None, sleep_between=0)
    assert summary["deleted"] == 1
    mock_garmin.delete_workout.assert_called_once_with("gw-stale")
    assert await pushes_repo.list_all() == []


@pytest.mark.asyncio
async def test_sse_events_emitted(tmp_db, mock_garmin):
    await _seed(tmp_db, [
        {"id": 1, "dow": 2, "date": "2026-04-14", "kind": "easy",
         "km": 10.0, "struct": _struct()},
        {"id": 2, "dow": 3, "date": "2026-04-15", "kind": "easy",
         "km": 8.0, "struct": _struct(8.0)},
    ])
    events: list[dict] = []
    await sync.run_sync(on_event=events.append, sleep_between=0)

    progress = [e for e in events if e["type"] == "progress"]
    done = [e for e in events if e["type"] == "done"]

    assert len(progress) >= 2
    assert progress[-1]["done"] == progress[-1]["total"]
    assert len(done) == 1
    assert done[0]["summary"]["created"] == 2


@pytest.mark.asyncio
async def test_lock_prevents_concurrent_sync(tmp_db, mock_garmin):
    await _seed(tmp_db, [
        {"id": 1, "dow": 2, "date": "2026-04-14", "kind": "easy",
         "km": 10.0, "struct": _struct()},
    ])
    async with sync._sync_lock:
        with pytest.raises(sync.SyncInProgressError):
            await sync.run_sync(on_event=lambda e: None, sleep_between=0)


@pytest.mark.asyncio
async def test_push_single_workout(tmp_db, mock_garmin):
    await _seed(tmp_db, [
        {"id": 1, "dow": 2, "date": "2026-04-14", "kind": "easy",
         "km": 10.0, "struct": _struct()},
    ])
    result = await sync.push_single(workout_id=1)
    assert result == "gw-1"
    p = await pushes_repo.get_by_workout_id(1)
    assert p is not None
    assert p.garmin_workout_id == "gw-1"


@pytest.mark.asyncio
async def test_push_single_re_pushes_when_hash_changes(tmp_db, mock_garmin):
    await _seed(tmp_db, [
        {"id": 1, "dow": 2, "date": "2026-04-14", "kind": "easy",
         "km": 10.0, "struct": _struct()},
    ])
    await pushes_repo.upsert(1, "gw-old", "2026-04-14", "stalehash")

    result = await sync.push_single(workout_id=1)
    mock_garmin.delete_workout.assert_called_once_with("gw-old")
    assert result == "gw-1"


@pytest.mark.asyncio
async def test_push_single_rest_workout_raises(tmp_db, mock_garmin):
    await _seed(tmp_db, [
        {"id": 1, "dow": 1, "date": "2026-04-13", "kind": "rest",
         "km": None, "struct": None},
    ])
    with pytest.raises(ValueError, match="rest"):
        await sync.push_single(workout_id=1)


@pytest.mark.asyncio
async def test_push_single_missing_workout_raises(tmp_db, mock_garmin):
    with pytest.raises(ValueError, match="not found"):
        await sync.push_single(workout_id=999)


@pytest.mark.asyncio
async def test_unsync_deletes_all_pushes(tmp_db, mock_garmin):
    await _seed(tmp_db, [
        {"id": 1, "dow": 2, "date": "2026-04-14", "kind": "easy",
         "km": 10.0, "struct": _struct()},
        {"id": 2, "dow": 3, "date": "2026-04-15", "kind": "easy",
         "km": 8.0, "struct": _struct(8.0)},
    ])
    await pushes_repo.upsert(1, "gw-1", "2026-04-14", "h1")
    await pushes_repo.upsert(2, "gw-2", "2026-04-15", "h2")

    count = await sync.unsync_all()
    assert count == 2
    assert mock_garmin.delete_workout.call_count == 2
    assert await pushes_repo.list_all() == []
