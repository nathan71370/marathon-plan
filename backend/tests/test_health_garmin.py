import pytest

from app.garmin.state import garmin_state


@pytest.fixture(autouse=True)
def _reset():
    garmin_state.set_idle()
    yield
    garmin_state.set_idle()


@pytest.mark.asyncio
async def test_health_reports_garmin_unauthenticated(client):
    r = await client.get("/api/health")
    assert r.json()["garmin"] == "unauthenticated"


@pytest.mark.asyncio
async def test_health_reports_garmin_ok(client):
    garmin_state.set_ok("Jane Doe")
    r = await client.get("/api/health")
    body = r.json()
    assert body["garmin"] == "ok"
    assert body["garmin_display_name"] == "Jane Doe"


@pytest.mark.asyncio
async def test_health_reports_mfa_pending(client):
    garmin_state.set_awaiting_mfa()
    r = await client.get("/api/health")
    assert r.json()["garmin"] == "mfa_pending"


@pytest.mark.asyncio
async def test_health_reports_error(client):
    garmin_state.set_error("bad pw")
    r = await client.get("/api/health")
    assert r.json()["garmin"] == "error"
