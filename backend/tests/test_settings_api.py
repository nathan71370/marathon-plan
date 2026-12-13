from app import settings as settings_module


async def test_calendar_url_returns_webcal(client, tmp_db, monkeypatch):
    monkeypatch.setattr(settings_module.settings, "ics_token", "abc123")
    r = await client.get(
        "/api/settings/calendar-url",
        headers={"host": "marathon.example.com"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["webcal_url"].startswith("webcal://marathon.example.com/api/ics/plan.ics?token=")
    assert "abc123" in body["webcal_url"]
    assert body["https_url"].startswith("https://marathon.example.com/api/ics/plan.ics?token=")


async def test_calendar_url_uses_request_host(client, tmp_db, monkeypatch):
    monkeypatch.setattr(settings_module.settings, "ics_token", "abc123")
    r = await client.get(
        "/api/settings/calendar-url",
        headers={"host": "example.test"},
    )
    assert r.status_code == 200
    assert "example.test" in r.json()["webcal_url"]
