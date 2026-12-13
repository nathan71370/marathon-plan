"""Pull orchestrator tests.

These use the `mock_garmin` fixture (MagicMock with phase-4 defaults).
We seed specific return values per test to steer the orchestrator.
"""
import json
from datetime import date, datetime, timezone

import pytest

from app.db import connect
from app.garmin import pull as pull_service
from app.repositories import activities as acts_repo


async def _seed_minimal_plan(tmp_db, workout_date: date) -> int:
    """Insert a plan+week+workout row and return the workout id.

    Zones JSON is a realistic dict so compute_verdict can look up Z2 bounds.
    """
    zones = {"Z1": {"bpm": [0, 119]}, "Z2": {"bpm": [119, 149]},
             "Z3": {"bpm": [150, 164]}, "Z4": {"bpm": [165, 179]},
             "Z5": {"bpm": [180, 220]}}
    async with connect(tmp_db) as c:
        await c.execute(
            "INSERT INTO plans (id, name, race_date, race_name, goal_time, "
            "target_pace, vma_kmh, hr_max, zones_json) "
            "VALUES (1, 'p', '2026-10-04', 'r', '3h40', '5:10', 15.5, 199, ?)",
            (json.dumps(zones),),
        )
        await c.execute(
            "INSERT INTO weeks (id, plan_id, number, start_date, end_date, "
            "phase, planned_km) "
            "VALUES (1, 1, 1, '2026-04-13', '2026-04-19', 'Base', 45)"
        )
        await c.execute(
            "INSERT INTO workouts (id, week_id, day_of_week, date, "
            "original_date, kind, distance_km, description) "
            "VALUES (42, 1, 2, ?, ?, 'easy', 10.0, 'd')",
            (workout_date.isoformat(), workout_date.isoformat()),
        )
        await c.commit()
    return 42


def _garmin_detail(gid: int, distance_m: float, duration_s: float,
                   start_iso: str, avg_hr: int = 145):
    return {
        "summaryDTO": {
            "startTimeGMT": start_iso,
            "distance": distance_m,
            "duration": duration_s,
            "averageSpeed": 2.8,
            "averageHR": avg_hr,
            "maxHR": avg_hr + 15,
            "averageRunCadence": 172,
        },
        "activityTypeDTO": {"typeKey": "running"},
    }


@pytest.mark.asyncio
async def test_pull_skips_already_stored(tmp_db, mock_garmin):
    await _seed_minimal_plan(tmp_db, date(2026, 4, 17))
    mock_garmin.list_recent_running.return_value = [
        {"activityId": 111, "startTimeGMT": "2026-04-17 07:00:00"},
    ]
    mock_garmin.get_activity_details.return_value = _garmin_detail(
        111, 10000.0, 3600.0, "2026-04-17T07:00:00.0"
    )
    mock_garmin.download_activity_fit.return_value = b"FITBLOB"

    s = await pull_service.pull_activities()
    assert s == {"fetched": 1, "matched": 1, "skipped": 0}

    # Second call: nothing new → fetched=0, skipped=1
    s2 = await pull_service.pull_activities()
    assert s2 == {"fetched": 0, "matched": 0, "skipped": 1}


@pytest.mark.asyncio
async def test_pull_matches_and_marks_workout_done(tmp_db, mock_garmin):
    w_id = await _seed_minimal_plan(tmp_db, date(2026, 4, 17))
    mock_garmin.list_recent_running.return_value = [
        {"activityId": 222, "startTimeGMT": "2026-04-17 07:00:00"},
    ]
    mock_garmin.get_activity_details.return_value = _garmin_detail(
        222, 10000.0, 3600.0, "2026-04-17T07:00:00.0"
    )
    mock_garmin.download_activity_fit.return_value = b""

    summary = await pull_service.pull_activities()
    assert summary["matched"] == 1

    got = await acts_repo.get("222")
    assert got and got.workout_id == w_id

    async with connect(tmp_db) as c:
        row = await (await c.execute(
            "SELECT status FROM workouts WHERE id=?", (w_id,)
        )).fetchone()
    assert row[0] == "done"


@pytest.mark.asyncio
async def test_pull_preserves_skipped_status(tmp_db, mock_garmin):
    """If the user marked a workout 'skipped', a match should NOT overwrite."""
    w_id = await _seed_minimal_plan(tmp_db, date(2026, 4, 17))
    async with connect(tmp_db) as c:
        await c.execute("UPDATE workouts SET status='skipped' WHERE id=?", (w_id,))
        await c.commit()

    mock_garmin.list_recent_running.return_value = [
        {"activityId": 333, "startTimeGMT": "2026-04-17 07:00:00"},
    ]
    mock_garmin.get_activity_details.return_value = _garmin_detail(
        333, 10000.0, 3600.0, "2026-04-17T07:00:00.0"
    )
    await pull_service.pull_activities()
    async with connect(tmp_db) as c:
        row = await (await c.execute(
            "SELECT status FROM workouts WHERE id=?", (w_id,)
        )).fetchone()
    assert row[0] == "skipped"


@pytest.mark.asyncio
async def test_pull_updates_last_pull_at(tmp_db, mock_garmin):
    """last_pull_at is stamped on every successful pull, even empty."""
    mock_garmin.list_recent_running.return_value = []
    await pull_service.pull_activities()
    async with connect(tmp_db) as c:
        row = await (await c.execute(
            "SELECT value FROM settings WHERE key='last_pull_at'"
        )).fetchone()
    assert row and row[0]   # non-empty iso string
    # Parseable ISO
    datetime.fromisoformat(row[0])


@pytest.mark.asyncio
async def test_pull_no_crash_when_not_authenticated(tmp_db, monkeypatch):
    """When Garmin isn't logged in, pull returns zero'd summary without raising."""
    from app.garmin import adapter as garmin_adapter

    async def _raise():
        raise garmin_adapter.NotAuthenticatedError("no creds")

    monkeypatch.setattr(garmin_adapter, "get_adapter", _raise)
    s = await pull_service.pull_activities()
    assert s == {"fetched": 0, "matched": 0, "skipped": 0}


@pytest.mark.asyncio
async def test_pull_fit_download_error_is_tolerated(tmp_db, mock_garmin):
    """A failed FIT download should not abort the pull — blob just stored as None."""
    await _seed_minimal_plan(tmp_db, date(2026, 4, 17))
    mock_garmin.list_recent_running.return_value = [
        {"activityId": 444, "startTimeGMT": "2026-04-17 07:00:00"},
    ]
    mock_garmin.get_activity_details.return_value = _garmin_detail(
        444, 10000.0, 3600.0, "2026-04-17T07:00:00.0"
    )
    mock_garmin.download_activity_fit.side_effect = RuntimeError("boom")

    s = await pull_service.pull_activities()
    assert s["fetched"] == 1
    got = await acts_repo.get("444")
    assert got is not None


@pytest.mark.asyncio
async def test_pull_matched_sets_verdict(tmp_db, mock_garmin):
    """Matched activity gets a verdict computed from workout zones."""
    await _seed_minimal_plan(tmp_db, date(2026, 4, 17))
    mock_garmin.list_recent_running.return_value = [
        {"activityId": 555, "startTimeGMT": "2026-04-17 07:00:00"},
    ]
    mock_garmin.get_activity_details.return_value = _garmin_detail(
        555, 10000.0, 3600.0, "2026-04-17T07:00:00.0"
    )
    await pull_service.pull_activities()
    got = await acts_repo.get("555")
    assert got is not None
    assert got.verdict is not None
    assert got.verdict.verdict in ("propre", "à surveiller", "notable")


@pytest.mark.asyncio
async def test_pull_unmatched_activity_has_no_verdict(tmp_db, mock_garmin):
    """No workout on that date → activity stored without workout_id and without verdict."""
    # No workout seeded
    mock_garmin.list_recent_running.return_value = [
        {"activityId": 666, "startTimeGMT": "2026-04-17 07:00:00"},
    ]
    mock_garmin.get_activity_details.return_value = _garmin_detail(
        666, 10000.0, 3600.0, "2026-04-17T07:00:00.0"
    )
    s = await pull_service.pull_activities()
    assert s["matched"] == 0
    got = await acts_repo.get("666")
    assert got is not None
    assert got.workout_id is None
    assert got.verdict is None


@pytest.mark.asyncio
async def test_pull_lock_exists():
    """The module-level asyncio.Lock is addressable for the scheduler task (Task 10)."""
    import asyncio
    assert isinstance(pull_service._lock, asyncio.Lock)


@pytest.mark.asyncio
async def test_pull_continues_after_activity_fetch_error(tmp_db, mock_garmin):
    """A failed get_activity_details for one activity must not abort the whole pull."""
    await _seed_minimal_plan(tmp_db, date(2026, 4, 17))
    mock_garmin.list_recent_running.return_value = [
        {"activityId": 701, "startTimeGMT": "2026-04-17 07:00:00"},
        {"activityId": 702, "startTimeGMT": "2026-04-17 08:00:00"},
    ]
    # Fail details ONLY for 701; 702 succeeds
    def _details(gid):
        if gid == "701":
            raise RuntimeError("transient 500")
        return _garmin_detail(int(gid), 10000.0, 3600.0, "2026-04-17T08:00:00.0")
    mock_garmin.get_activity_details.side_effect = _details
    mock_garmin.download_activity_fit.return_value = b""

    s = await pull_service.pull_activities()
    # 702 should be fetched and matched; 701 is skipped by error boundary.
    assert s["fetched"] == 1
    got_701 = await acts_repo.get("701")
    got_702 = await acts_repo.get("702")
    assert got_701 is None
    assert got_702 is not None


@pytest.mark.asyncio
async def test_pull_stamps_last_pull_at_even_if_row_nuked(tmp_db, mock_garmin):
    """If someone DELETEs the settings row, the next pull must self-heal via UPSERT."""
    async with connect(tmp_db) as c:
        await c.execute("DELETE FROM settings WHERE key='last_pull_at'")
        await c.commit()
    mock_garmin.list_recent_running.return_value = []
    await pull_service.pull_activities()
    async with connect(tmp_db) as c:
        row = await (await c.execute(
            "SELECT value FROM settings WHERE key='last_pull_at'"
        )).fetchone()
    assert row and row[0]


@pytest.mark.asyncio
async def test_pull_populates_hr_zones_plan(tmp_db, mock_garmin):
    from pathlib import Path
    await _seed_minimal_plan(tmp_db, date(2026, 4, 18))

    fit_blob = (Path(__file__).parent / "fixtures" / "tiny.fit").read_bytes()

    mock_garmin.list_recent_running.return_value = [
        {"activityId": 999, "startTimeGMT": "2026-04-18 07:00:00"},
    ]
    mock_garmin.get_activity_details.return_value = _garmin_detail(
        999, 10000.0, 3600.0, "2026-04-18T07:00:00.0", avg_hr=142,
    )
    mock_garmin.download_activity_fit.return_value = fit_blob

    summary = await pull_service.pull_activities()
    assert summary["fetched"] == 1

    got = await acts_repo.get("999")
    assert got is not None
    # tiny.fit HR sequence: [120, 125, 130, 135, 140, 145, 150, 155, 160, 165]
    # 10 samples total. Plan zones Z2=[119,149], Z3=[150,164]:
    # 120,125,130,135,140,145 → z2 (6 samples)
    # 150,155,160 → z3 (3 samples)
    # 165 → z4 or z5 depending on bounds (upper of Z3=164, Z4=[165,179])
    # Duration weighting: first 9 samples × 1s gap + last × 1s default = 10s.
    assert got.hr_zones_plan.get("z2", 0) >= 5
    assert got.hr_zones_plan.get("z3", 0) >= 2


@pytest.mark.asyncio
async def test_pull_skips_pre_plan_activities(tmp_db, mock_garmin):
    # _seed_minimal_plan sets weeks.start_date = '2026-04-13'
    await _seed_minimal_plan(tmp_db, date(2026, 4, 15))

    # Return two activities: one before plan start, one after.
    mock_garmin.list_recent_running.return_value = [
        {"activityId": 111, "startTimeGMT": "2026-04-15 07:00:00"},
        {"activityId": 222, "startTimeGMT": "2026-04-01 07:00:00"},
    ]

    # Use a side_effect to return the right detail per activity id.
    def _detail(activity_id):
        if str(activity_id) == "111":
            return _garmin_detail(111, 5000.0, 1500.0, "2026-04-15T07:00:00.0")
        return _garmin_detail(222, 5000.0, 1500.0, "2026-04-01T07:00:00.0")

    mock_garmin.get_activity_details.side_effect = _detail
    mock_garmin.download_activity_fit.return_value = b""

    summary = await pull_service.pull_activities()
    # Only the in-plan activity gets persisted.
    assert summary["fetched"] == 1

    assert (await acts_repo.get("111")) is not None
    assert (await acts_repo.get("222")) is None


# ── reliability of the pull ─────────────────────────────────────────────
@pytest.mark.asyncio
async def test_pull_pre_plan_activity_is_not_downloaded(tmp_db, mock_garmin):
    await _seed_minimal_plan(tmp_db, date(2026, 4, 17))
    mock_garmin.list_recent_running.return_value = [
        {"activityId": 7, "startTimeLocal": "2026-03-01 08:00:00"},
    ]
    result = await pull_service.pull_activities()
    assert result["fetched"] == 0
    mock_garmin.get_activity_details.assert_not_called()
    mock_garmin.download_activity_fit.assert_not_called()


@pytest.mark.asyncio
async def test_pull_skips_an_activity_garmin_has_not_processed_yet(tmp_db, mock_garmin):
    await _seed_minimal_plan(tmp_db, date(2026, 4, 17))
    mock_garmin.list_recent_running.return_value = [
        {"activityId": 8, "startTimeLocal": "2026-04-17 09:00:00"},
    ]
    mock_garmin.get_activity_details.return_value = _garmin_detail(
        8, 0, 0, "2026-04-17 07:00:00"
    )
    assert (await pull_service.pull_activities())["fetched"] == 0
    assert not await acts_repo.exists("8")
    # ready on the next pull
    mock_garmin.get_activity_details.return_value = _garmin_detail(
        8, 10000, 3600, "2026-04-17 07:00:00"
    )
    result = await pull_service.pull_activities()
    assert result["fetched"] == 1 and result["matched"] == 1


@pytest.mark.asyncio
async def test_pull_reads_older_pages_until_something_known(tmp_db, mock_garmin):
    await _seed_minimal_plan(tmp_db, date(2026, 4, 17))
    pages = {
        0: [{"activityId": 100 + i, "startTimeLocal": "2026-05-20 08:00:00"}
            for i in range(pull_service.PAGE_SIZE)],
        20: [{"activityId": 200, "startTimeLocal": "2026-05-01 08:00:00"}],
    }
    mock_garmin.list_recent_running.side_effect = (
        lambda *, limit, start: pages.get(start, [])
    )
    mock_garmin.get_activity_details.side_effect = lambda gid: _garmin_detail(
        int(gid), 5000, 1800, "2026-05-20 06:00:00"
    )
    result = await pull_service.pull_activities()
    assert result["fetched"] == pull_service.PAGE_SIZE + 1
    assert await acts_repo.exists("200")
    # second pull: the first page is all known, no older page is read
    mock_garmin.list_recent_running.reset_mock()
    result = await pull_service.pull_activities()
    assert result["fetched"] == 0
    assert mock_garmin.list_recent_running.call_count == 1


@pytest.mark.asyncio
async def test_pull_uses_the_local_day_and_never_double_books(tmp_db, mock_garmin):
    """A run at 00:30 local time (22:30 UTC the day before) belongs to the
    local day; a second run the same day does not take the same session."""
    await _seed_minimal_plan(tmp_db, date(2026, 4, 18))
    mock_garmin.list_recent_running.return_value = [
        {"activityId": 1, "startTimeLocal": "2026-04-18 00:30:00"},
        {"activityId": 2, "startTimeLocal": "2026-04-18 18:00:00"},
    ]

    def detail(gid):
        d = _garmin_detail(
            int(gid), 9800 if gid == "1" else 9000, 3600,
            "2026-04-17 22:30:00" if gid == "1" else "2026-04-18 16:00:00",
        )
        d["summaryDTO"]["startTimeLocal"] = (
            "2026-04-18 00:30:00" if gid == "1" else "2026-04-18 18:00:00"
        )
        return d

    mock_garmin.get_activity_details.side_effect = detail
    result = await pull_service.pull_activities()
    assert result == {"fetched": 2, "matched": 1, "skipped": 0}
    first, second = await acts_repo.get("1"), await acts_repo.get("2")
    assert first.local_date == date(2026, 4, 18)
    assert first.workout_id == 42 and first.match_source == "auto"
    assert second.workout_id is None


@pytest.mark.asyncio
async def test_pull_matches_an_older_activity_once_a_session_fits(tmp_db, mock_garmin):
    await _seed_minimal_plan(tmp_db, date(2026, 4, 17))
    mock_garmin.list_recent_running.return_value = [
        {"activityId": 9, "startTimeLocal": "2026-04-15 08:00:00"},
    ]
    mock_garmin.get_activity_details.return_value = _garmin_detail(
        9, 10000, 3600, "2026-04-15 06:00:00"
    )
    assert (await pull_service.pull_activities())["matched"] == 0
    # the session is moved to the day of the run
    async with connect(tmp_db) as c:
        await c.execute("UPDATE workouts SET date = '2026-04-15' WHERE id = 42")
        await c.commit()
    assert (await pull_service.pull_activities())["matched"] == 1
    assert (await acts_repo.get("9")).workout_id == 42
