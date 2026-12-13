import pytest
from cryptography.fernet import Fernet

from app import crypto
from app.garmin import adapter as garmin_adapter
from app.garmin.state import garmin_state


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    monkeypatch.setattr(
        crypto.settings, "encryption_key", Fernet.generate_key().decode()
    )
    garmin_state.set_idle()
    garmin_adapter.set_adapter_for_tests(None)
    yield
    garmin_state.set_idle()
    garmin_adapter.set_adapter_for_tests(None)


@pytest.mark.asyncio
async def test_post_credentials_triggers_login_and_returns_ok(
    client, mock_garmin, monkeypatch
):
    async def fake_login(email, password):
        garmin_state.set_ok("Jane Doe")
        return mock_garmin

    monkeypatch.setattr(garmin_adapter, "login", fake_login)

    r = await client.post(
        "/api/admin/garmin-credentials",
        json={"email": "me@example.com", "password": "pw"},
    )
    assert r.status_code == 202
    assert r.json()["state"] == "ok"


@pytest.mark.asyncio
async def test_post_credentials_returns_awaiting_mfa(client, monkeypatch):
    import asyncio

    async def fake_login(email, password):
        garmin_state.set_awaiting_mfa()
        await asyncio.sleep(10)  # stays awaiting

    monkeypatch.setattr(garmin_adapter, "login", fake_login)

    r = await client.post(
        "/api/admin/garmin-credentials",
        json={"email": "me@example.com", "password": "pw"},
    )
    assert r.status_code == 202
    assert r.json()["state"] == "awaiting_mfa"


@pytest.mark.asyncio
async def test_get_auth_state_ok(client):
    garmin_state.set_ok("Jane Doe")
    r = await client.get("/api/admin/garmin-auth-state")
    assert r.status_code == 200
    body = r.json()
    assert body["state"] == "ok"
    assert body["garmin_display_name"] == "Jane Doe"


@pytest.mark.asyncio
async def test_get_auth_state_awaiting_mfa(client):
    garmin_state.set_awaiting_mfa()
    r = await client.get("/api/admin/garmin-auth-state")
    assert r.json()["state"] == "awaiting_mfa"


@pytest.mark.asyncio
async def test_get_auth_state_error(client):
    garmin_state.set_error("bad password")
    r = await client.get("/api/admin/garmin-auth-state")
    body = r.json()
    assert body["state"] == "error"
    assert body["error"] == "bad password"


@pytest.mark.asyncio
async def test_post_mfa_code(client):
    r = await client.post("/api/admin/mfa", json={"code": "123456"})
    assert r.status_code == 200
    assert r.json() == {"ok": True}
    # The code is now queued; a waiting login would pick it up.
    got = garmin_state.get_mfa_code_sync(timeout=1.0)
    assert got == "123456"


@pytest.mark.asyncio
async def test_post_mfa_rejects_invalid_code(client):
    r = await client.post("/api/admin/mfa", json={"code": "abc"})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_delete_credentials_clears_all(client, tmp_path, monkeypatch):
    from app.repositories import credentials as creds_repo
    await creds_repo.save("me@example.com", "pw")

    token_dir = tmp_path / "tokens"
    token_dir.mkdir()
    (token_dir / "session.json").write_text("{}")
    monkeypatch.setattr(garmin_adapter.settings, "token_dir", token_dir)

    r = await client.delete("/api/admin/garmin-credentials")
    assert r.status_code == 200
    assert r.json() == {"ok": True}
    assert await creds_repo.load() is None
    assert garmin_state.state == "idle"
    assert not any(token_dir.iterdir())
