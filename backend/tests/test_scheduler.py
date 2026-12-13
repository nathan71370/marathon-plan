"""Scheduler tests. Tests disable the global scheduler via the autouse
fixture added in conftest.py; here we instantiate PullScheduler directly.
"""
import pytest

from app.scheduler import PullScheduler


@pytest.mark.asyncio
async def test_default_interval_is_15(tmp_db):
    s = PullScheduler()
    await s.start()
    try:
        assert s.current_interval_minutes == 15
    finally:
        await s.stop()


@pytest.mark.asyncio
async def test_reads_interval_from_db(tmp_db):
    from app.db import connect
    async with connect(tmp_db) as c:
        await c.execute(
            "UPDATE settings SET value='5' WHERE key='polling_interval_minutes'"
        )
        await c.commit()
    s = PullScheduler()
    await s.start()
    try:
        assert s.current_interval_minutes == 5
    finally:
        await s.stop()


@pytest.mark.asyncio
async def test_invalid_interval_falls_back_to_15(tmp_db):
    from app.db import connect
    async with connect(tmp_db) as c:
        await c.execute(
            "UPDATE settings SET value='garbage' WHERE key='polling_interval_minutes'"
        )
        await c.commit()
    s = PullScheduler()
    await s.start()
    try:
        assert s.current_interval_minutes == 15
    finally:
        await s.stop()


@pytest.mark.asyncio
async def test_tick_now_calls_pull(tmp_db, mock_garmin):
    mock_garmin.list_recent_running.return_value = []
    s = PullScheduler()
    await s.start()
    try:
        summary = await s.tick_now()
        assert summary == {"fetched": 0, "matched": 0, "skipped": 0}
    finally:
        await s.stop()


@pytest.mark.asyncio
async def test_stop_is_idempotent(tmp_db):
    s = PullScheduler()
    await s.start()
    await s.stop()
    await s.stop()   # second stop must not raise


@pytest.mark.asyncio
async def test_get_scheduler_is_singleton():
    from app.scheduler import get_scheduler
    a = get_scheduler()
    b = get_scheduler()
    assert a is b


@pytest.mark.asyncio
async def test_start_is_idempotent(tmp_db):
    """Calling start() twice must not raise — supports lifespan reinvocation."""
    s = PullScheduler()
    await s.start()
    try:
        await s.start()   # must be a no-op
        assert s._scheduler.running is True
    finally:
        await s.stop()
