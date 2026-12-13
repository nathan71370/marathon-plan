"""API tests for /api/activities and POST /api/garmin/pull-activities."""
from datetime import date, datetime, timezone

import pytest

from app.db import connect
from app.models.activity import Activity
from app.repositories import activities as repo


async def _seed_workout(tmp_db, w_id: int, d: date) -> None:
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
            "original_date, kind, distance_km, description, status) "
            "VALUES (?, 1, 2, ?, ?, 'easy', 10.0, 'd', 'planned')",
            (w_id, d.isoformat(), d.isoformat()),
        )
        await c.commit()


def _sample_activity(id_: str, workout_id: int | None = None,
                     start: datetime | None = None) -> Activity:
    return Activity(
        id=id_,
        workout_id=workout_id,
        start_time=start or datetime(2026, 4, 17, 7, 0, tzinfo=timezone.utc),
        type="running",
        distance_m=10000,
        duration_s=3600,
        avg_pace_s_per_km=360,
    )


# ── POST /api/garmin/pull-activities ─────────────────────────────────
@pytest.mark.asyncio
async def test_pull_activities_endpoint_empty(client, tmp_db, mock_garmin):
    mock_garmin.list_recent_running.return_value = []
    r = await client.post("/api/garmin/pull-activities")
    assert r.status_code == 200
    assert r.json() == {"fetched": 0, "matched": 0}


@pytest.mark.asyncio
async def test_pull_activities_endpoint_forwards_counts(
    client, tmp_db, mock_garmin
):
    await _seed_workout(tmp_db, 42, date(2026, 4, 17))
    mock_garmin.list_recent_running.return_value = [
        {"activityId": 101, "startTimeGMT": "2026-04-17 07:00:00"},
    ]
    mock_garmin.get_activity_details.return_value = {
        "summaryDTO": {
            "startTimeGMT": "2026-04-17T07:00:00.0",
            "distance": 10000.0, "duration": 3600.0,
            "averageSpeed": 2.78, "averageHR": 145,
        },
        "activityTypeDTO": {"typeKey": "running"},
    }
    r = await client.post("/api/garmin/pull-activities")
    assert r.status_code == 200
    assert r.json() == {"fetched": 1, "matched": 1}


# ── GET /api/activities ──────────────────────────────────────────────
@pytest.mark.asyncio
async def test_list_activities_default_order_desc(client, tmp_db):
    await _seed_workout(tmp_db, 1, date(2026, 4, 17))
    await repo.insert(_sample_activity(
        "A1", workout_id=1,
        start=datetime(2026, 4, 17, 7, 0, tzinfo=timezone.utc),
    ))
    await repo.insert(_sample_activity(
        "A2",
        start=datetime(2026, 4, 10, 7, 0, tzinfo=timezone.utc),
    ))
    r = await client.get("/api/activities")
    assert r.status_code == 200
    ids = [a["id"] for a in r.json()]
    assert ids == ["A1", "A2"]   # DESC by start_time


@pytest.mark.asyncio
async def test_list_activities_filter_matched_false(client, tmp_db):
    await _seed_workout(tmp_db, 1, date(2026, 4, 17))
    await repo.insert(_sample_activity("A1", workout_id=1))
    await repo.insert(_sample_activity("A2"))
    r = await client.get("/api/activities?matched=false")
    assert [a["id"] for a in r.json()] == ["A2"]


@pytest.mark.asyncio
async def test_list_activities_filter_since(client, tmp_db):
    await repo.insert(_sample_activity(
        "OLD", start=datetime(2026, 4, 10, 7, 0, tzinfo=timezone.utc)
    ))
    await repo.insert(_sample_activity(
        "NEW", start=datetime(2026, 4, 17, 7, 0, tzinfo=timezone.utc)
    ))
    r = await client.get("/api/activities?since=2026-04-15T00:00:00Z")
    assert [a["id"] for a in r.json()] == ["NEW"]


@pytest.mark.asyncio
async def test_list_activities_bad_since_returns_400(client, tmp_db):
    r = await client.get("/api/activities?since=not-a-date")
    assert r.status_code == 400


# ── GET /api/activities/{id} ────────────────────────────────────────
@pytest.mark.asyncio
async def test_get_activity_ok(client, tmp_db):
    await repo.insert(_sample_activity("AX"))
    r = await client.get("/api/activities/AX")
    assert r.status_code == 200
    assert r.json()["id"] == "AX"


@pytest.mark.asyncio
async def test_get_activity_404(client, tmp_db):
    r = await client.get("/api/activities/nope")
    assert r.status_code == 404


# ── POST /api/activities/{id}/match ─────────────────────────────────
@pytest.mark.asyncio
async def test_match_activity_sets_workout_and_status(client, tmp_db):
    await _seed_workout(tmp_db, 7, date(2026, 4, 17))
    await repo.insert(_sample_activity("M1"))
    r = await client.post("/api/activities/M1/match", json={"workout_id": 7})
    assert r.status_code == 200
    assert r.json()["workout_id"] == 7
    async with connect(tmp_db) as c:
        row = await (await c.execute(
            "SELECT status FROM workouts WHERE id=7"
        )).fetchone()
    assert row[0] == "done"


@pytest.mark.asyncio
async def test_match_activity_preserves_skipped_status(client, tmp_db):
    await _seed_workout(tmp_db, 8, date(2026, 4, 17))
    async with connect(tmp_db) as c:
        await c.execute("UPDATE workouts SET status='skipped' WHERE id=8")
        await c.commit()
    await repo.insert(_sample_activity("M2"))
    r = await client.post("/api/activities/M2/match", json={"workout_id": 8})
    assert r.status_code == 200
    async with connect(tmp_db) as c:
        row = await (await c.execute(
            "SELECT status FROM workouts WHERE id=8"
        )).fetchone()
    assert row[0] == "skipped"


@pytest.mark.asyncio
async def test_match_activity_404_on_unknown_activity(client, tmp_db):
    await _seed_workout(tmp_db, 9, date(2026, 4, 17))
    r = await client.post("/api/activities/nope/match", json={"workout_id": 9})
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_match_activity_404_on_unknown_workout(client, tmp_db):
    await repo.insert(_sample_activity("M3"))
    r = await client.post("/api/activities/M3/match", json={"workout_id": 999})
    assert r.status_code == 404


# ── DELETE /api/activities/{id}/match ───────────────────────────────
@pytest.mark.asyncio
async def test_unmatch_activity_clears_workout_id(client, tmp_db):
    await _seed_workout(tmp_db, 10, date(2026, 4, 17))
    await repo.insert(_sample_activity("U1", workout_id=10))
    r = await client.delete("/api/activities/U1/match")
    assert r.status_code == 200
    assert r.json()["workout_id"] is None


@pytest.mark.asyncio
async def test_unmatch_gives_the_session_back_and_stays_manual(client, tmp_db):
    """Unlinking by hand: the session is planned again, and the automatic
    matching must not link the activity back."""
    await _seed_workout(tmp_db, 11, date(2026, 4, 17))
    await repo.insert(_sample_activity("U2"))
    r = await client.post("/api/activities/reconcile")
    assert r.json() == {"examined": 1, "matched": 1}
    got = await repo.get("U2")
    assert got.workout_id == 11 and got.match_source == "auto"
    assert got.verdict is not None

    r = await client.delete("/api/activities/U2/match")
    assert r.json()["match_source"] == "manual"
    async with connect(tmp_db) as c:
        row = await (await c.execute(
            "SELECT status FROM workouts WHERE id=11"
        )).fetchone()
    assert row[0] == "planned"

    r = await client.post("/api/activities/reconcile")
    assert r.json() == {"examined": 0, "matched": 0}
    assert (await repo.get("U2")).workout_id is None


@pytest.mark.asyncio
async def test_unmatch_keeps_a_status_the_runner_chose(client, tmp_db):
    await _seed_workout(tmp_db, 11, date(2026, 4, 17))
    async with connect(tmp_db) as c:
        await c.execute("UPDATE workouts SET status='skipped' WHERE id=11")
        await c.commit()
    await repo.insert(_sample_activity("U3", workout_id=11))
    await client.delete("/api/activities/U3/match")
    async with connect(tmp_db) as c:
        row = await (await c.execute(
            "SELECT status FROM workouts WHERE id=11"
        )).fetchone()
    assert row[0] == "skipped"


@pytest.mark.asyncio
async def test_manual_match_frees_the_previous_activity_and_sets_verdict(client, tmp_db):
    await _seed_workout(tmp_db, 11, date(2026, 4, 17))
    await repo.insert(_sample_activity("M1"))
    await repo.insert(_sample_activity(
        "M2", start=datetime(2026, 4, 17, 17, 0, tzinfo=timezone.utc)
    ))
    await client.post("/api/activities/reconcile")
    first = await repo.get("M1")
    assert first.workout_id == 11  # the earlier run took the session

    r = await client.post("/api/activities/M2/match", json={"workout_id": 11})
    assert r.status_code == 200
    body = r.json()
    assert body["workout_id"] == 11 and body["match_source"] == "manual"
    assert body["verdict"] is not None
    assert (await repo.get("M1")).workout_id is None


@pytest.mark.asyncio
async def test_short_run_marks_the_session_partial(client, tmp_db):
    await _seed_workout(tmp_db, 11, date(2026, 4, 17))
    short = _sample_activity("S1")
    short.distance_m = 6000
    await repo.insert(short)
    await client.post("/api/activities/reconcile")
    async with connect(tmp_db) as c:
        row = await (await c.execute(
            "SELECT status FROM workouts WHERE id=11"
        )).fetchone()
    assert row[0] == "partial"


@pytest.mark.asyncio
async def test_unmatch_activity_404(client, tmp_db):
    r = await client.delete("/api/activities/nope/match")
    assert r.status_code == 404


# ── GET /api/activities/{id}/raw ────────────────────────────────────
@pytest.mark.asyncio
async def test_get_activity_raw_returns_fit(client, tmp_db):
    await repo.insert(_sample_activity("R1"), raw_fit_blob=b"FITBYTES")
    r = await client.get("/api/activities/R1/raw")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/octet-stream"
    assert r.content == b"FITBYTES"


@pytest.mark.asyncio
async def test_get_activity_raw_404_when_no_blob(client, tmp_db):
    await repo.insert(_sample_activity("R2"))   # no blob
    r = await client.get("/api/activities/R2/raw")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_get_activity_raw_404_when_unknown(client, tmp_db):
    r = await client.get("/api/activities/nope/raw")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_match_activity_422_on_nonpositive_workout_id(client, tmp_db):
    await repo.insert(_sample_activity("V1"))
    r = await client.post("/api/activities/V1/match", json={"workout_id": 0})
    assert r.status_code == 422
    r2 = await client.post("/api/activities/V1/match", json={"workout_id": -5})
    assert r2.status_code == 422
