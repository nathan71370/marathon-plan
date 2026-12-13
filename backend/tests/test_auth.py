# backend/tests/test_auth.py
import pytest
from app import settings as settings_module

@pytest.fixture
async def client_with_auth(tmp_db, monkeypatch):
    monkeypatch.setattr(settings_module.settings, "auth_token", "testtoken123")
    from httpx import AsyncClient, ASGITransport
    from app.main import create_app
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as c:
        yield c

async def test_health_is_public(client_with_auth):
    r = await client_with_auth.get("/api/health")
    assert r.status_code == 200

async def test_protected_endpoint_rejects_no_cookie(client_with_auth):
    r = await client_with_auth.get("/api/plan")    # the middleware rejects before any route runs
    assert r.status_code in (401, 404)             # 401 si middleware rejette, 404 si route manque
    # it must be a 401:
    assert r.status_code == 401

async def test_login_wrong_token(client_with_auth):
    r = await client_with_auth.post("/api/admin/login", json={"token": "wrong"})
    assert r.status_code == 401

async def test_login_sets_cookie(client_with_auth):
    r = await client_with_auth.post("/api/admin/login", json={"token": "testtoken123"})
    assert r.status_code == 200
    assert "auth" in r.cookies
    assert r.cookies["auth"] == "testtoken123"

async def test_dev_mode_bypasses_auth(client):   # client = fixture sans auth_token
    r = await client.get("/api/health")
    assert r.status_code == 200
