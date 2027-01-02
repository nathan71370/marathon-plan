import pytest
from pydantic import ValidationError

from app import settings as settings_module
from app.settings import Settings


async def test_config_without_home_url(client):
    r = await client.get("/api/config")
    assert r.status_code == 200
    assert r.json() == {"home_url": None}


async def test_config_hands_over_home_url(client, monkeypatch):
    monkeypatch.setattr(settings_module.settings, "home_url", "https://start.example.com")
    r = await client.get("/api/config")
    assert r.json() == {"home_url": "https://start.example.com"}


async def test_config_needs_sign_in(tmp_db, monkeypatch):
    monkeypatch.setattr(settings_module.settings, "auth_token", "testtoken123")
    from httpx import ASGITransport, AsyncClient

    from app.main import create_app
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as c:
        assert (await c.get("/api/config")).status_code == 401


def test_home_url_is_read_without_prefix(monkeypatch):
    monkeypatch.setenv("HOME_URL", "https://start.example.com")
    assert Settings(_env_file=None).home_url == "https://start.example.com"


def test_home_url_must_be_http(monkeypatch):
    monkeypatch.setenv("HOME_URL", "javascript:alert(1)")
    with pytest.raises(ValidationError, match="not an http"):
        Settings(_env_file=None)
