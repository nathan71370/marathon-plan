import datetime as dt

import pytest

from app.db import init_db
from app.webpush.recap import build_recap_payload, should_run_today


@pytest.fixture
async def db(tmp_path, monkeypatch):
    from app.settings import settings as s
    monkeypatch.setattr(s, "db_path", tmp_path / "t.db")
    await init_db()


@pytest.mark.asyncio
async def test_build_recap_payload_with_workout(db, monkeypatch):
    from app.webpush import recap as r
    async def fake_get_today_workout():
        return {
            "id": 42,
            "kind": "long_run",
            "distance_km": 19.0,
            "description": "LR Z2 5:50-6:10/km",
            "day_label": "Vendredi",
        }
    monkeypatch.setattr(r, "_get_today_workout", fake_get_today_workout)

    payload = await build_recap_payload()
    assert payload is not None
    assert "19" in payload["title"] or "Long" in payload["title"]
    assert payload["data"]["workout_id"] == 42
    assert payload["tag"] == "daily-workout"


@pytest.mark.asyncio
async def test_build_recap_returns_none_on_rest_day(db, monkeypatch):
    from app.webpush import recap as r
    async def fake_get_today_workout():
        return {"id": 5, "kind": "rest", "distance_km": None,
                "description": "Repos", "day_label": "Lundi"}
    monkeypatch.setattr(r, "_get_today_workout", fake_get_today_workout)

    payload = await build_recap_payload()
    assert payload is None


def test_should_run_today_honors_enabled_flag():
    settings = {
        "morning_recap_enabled": "false",
        "morning_recap_days": "1,2,3,4,5,6,7",
    }
    assert should_run_today(settings, weekday=3) is False


def test_should_run_today_honors_days_filter():
    settings = {
        "morning_recap_enabled": "true",
        "morning_recap_days": "1,2,3,4,5",
    }
    assert should_run_today(settings, weekday=3) is True
    assert should_run_today(settings, weekday=6) is False


def test_should_run_today_malformed_days_returns_false_conservative():
    settings = {"morning_recap_enabled": "true", "morning_recap_days": "garbage"}
    assert should_run_today(settings, weekday=3) is False


from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio
async def test_put_morning_recap_persists(tmp_path, monkeypatch):
    from app.settings import settings as s
    monkeypatch.setattr(s, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(s, "encryption_key", "7tLKEI6iOe2RtG6yV5NrSujMvpXCvxhU0Q3QMzfFVYw=")
    monkeypatch.setattr(s, "auth_token", "")
    monkeypatch.setattr(s, "scheduler_enabled", False)

    from app.main import create_app
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as c:
        async with app.router.lifespan_context(app):
            body = {"enabled": True, "time_hhmm": "06:45", "days": [1, 2, 3, 4, 5]}
            r = await c.put("/api/settings/morning-recap", json=body)
            assert r.status_code == 200
            r2 = await c.get("/api/settings/morning-recap")
            assert r2.json() == {"enabled": True, "time_hhmm": "06:45", "days": [1, 2, 3, 4, 5]}


@pytest.mark.asyncio
async def test_put_rejects_malformed_time(tmp_path, monkeypatch):
    from app.settings import settings as s
    monkeypatch.setattr(s, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(s, "encryption_key", "7tLKEI6iOe2RtG6yV5NrSujMvpXCvxhU0Q3QMzfFVYw=")
    monkeypatch.setattr(s, "auth_token", "")
    monkeypatch.setattr(s, "scheduler_enabled", False)
    from app.main import create_app
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as c:
        async with app.router.lifespan_context(app):
            r = await c.put("/api/settings/morning-recap",
                            json={"enabled": True, "time_hhmm": "25:99", "days": [1]})
            assert r.status_code == 422


@pytest.mark.asyncio
async def test_put_rejects_days_out_of_range(tmp_path, monkeypatch):
    from app.settings import settings as s
    monkeypatch.setattr(s, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(s, "encryption_key", "7tLKEI6iOe2RtG6yV5NrSujMvpXCvxhU0Q3QMzfFVYw=")
    monkeypatch.setattr(s, "auth_token", "")
    monkeypatch.setattr(s, "scheduler_enabled", False)
    from app.main import create_app
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as c:
        async with app.router.lifespan_context(app):
            for bad in (0, 8, -1):
                r = await c.put("/api/settings/morning-recap",
                                json={"enabled": True, "time_hhmm": "07:00", "days": [bad]})
                assert r.status_code == 400, f"days=[{bad}] should 400"
