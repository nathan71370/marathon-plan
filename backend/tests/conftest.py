# backend/tests/conftest.py
import pytest
import tempfile
from pathlib import Path
from unittest.mock import MagicMock
from httpx import AsyncClient, ASGITransport
from app.main import create_app
from app.db import init_db
from app import settings as settings_module
from app.garmin import adapter as garmin_adapter

@pytest.fixture(autouse=True)
def _disable_scheduler(monkeypatch):
    """Prevent APScheduler from firing during tests. PullScheduler instances
    constructed directly by tests still work (they bypass the lifespan gate)."""
    monkeypatch.setattr(settings_module.settings, "scheduler_enabled", False)


@pytest.fixture
async def tmp_db(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "test.db"
        monkeypatch.setattr(settings_module.settings, "db_path", path)
        await init_db(path)
        yield path

@pytest.fixture
async def client(tmp_db):
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
def mock_garmin():
    """Injects a MagicMock as the active GarminAdapter.

    Pre-wired behavior:
      - create_workout returns sequential IDs "gw-1", "gw-2", ...
      - other methods are no-ops
      - display_name returns "Test User"
    """
    m = MagicMock()
    counter = {"n": 0}

    def _create(payload):
        counter["n"] += 1
        return f"gw-{counter['n']}"

    m.create_workout.side_effect = _create
    m.schedule_workout.return_value = None
    m.delete_workout.return_value = None
    m.display_name.return_value = "Test User"
    # phase 4 — reader defaults (tests can override per-call via .return_value)
    m.list_recent_running.return_value = []
    m.get_activity_details.return_value = {}
    m.get_activity_splits.return_value = {}
    m.get_activity_hr_in_timezones.return_value = []
    m.download_activity_fit.return_value = b""
    garmin_adapter.set_adapter_for_tests(m)
    yield m
    garmin_adapter.set_adapter_for_tests(None)


@pytest.fixture(autouse=True)
def _reset_scheduler_singleton():
    """Isolate the scheduler singleton across tests.

    Task 11 and beyond will call `get_scheduler()` from routers; without
    this reset a scheduler started in one test would still be running
    when the next test runs.
    """
    yield
    from app import scheduler as scheduler_module
    if scheduler_module._singleton is not None:
        s = scheduler_module._singleton
        if s._scheduler.running:
            s._scheduler.shutdown(wait=False)
    scheduler_module._singleton = None
