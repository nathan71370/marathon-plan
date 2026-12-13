import pytest


@pytest.mark.asyncio
async def test_health_exposes_last_pull_null_initially(client, tmp_db):
    r = await client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert "last_pull_at" in body
    # Seed value is empty string; surfaced as None to the client.
    assert body["last_pull_at"] is None


@pytest.mark.asyncio
async def test_health_exposes_last_pull_after_pull(client, tmp_db, mock_garmin):
    mock_garmin.list_recent_running.return_value = []
    r0 = await client.post("/api/garmin/pull-activities")
    assert r0.status_code == 200
    r = await client.get("/api/health")
    body = r.json()
    assert body["last_pull_at"] is not None
    # ISO-parseable
    from datetime import datetime
    datetime.fromisoformat(body["last_pull_at"])
