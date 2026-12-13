import pytest
from pathlib import Path
from scripts.seed_from_xlsx import seed

FIXTURE = Path(__file__).parent / "fixtures" / "plan_marathon_lyon_final.xlsx"


@pytest.mark.asyncio
async def test_export_format(client, tmp_db):
    await seed(FIXTURE, tmp_db)
    r = await client.get("/api/plan/export.json")
    assert r.status_code == 200
    assert "application/json" in r.headers["content-type"]
    cd = r.headers.get("content-disposition", "")
    assert "attachment" in cd
    assert ".json" in cd
    data = r.json()
    assert data["version"] == "1"
    assert "exported_at" in data
    assert data["plan"]["name"] == "Run In Lyon 2026"
    assert len(data["weeks"]) == 25
    assert data["weeks"][0]["workouts"][0]["kind"] == "easy"


@pytest.mark.asyncio
async def test_export_has_no_secrets(client, tmp_db):
    await seed(FIXTURE, tmp_db)
    r = await client.get("/api/plan/export.json")
    body = r.text
    assert "encryption_key" not in body
    assert "garmin_email" not in body
    assert "auth_token" not in body
    assert "vapid_private" not in body
