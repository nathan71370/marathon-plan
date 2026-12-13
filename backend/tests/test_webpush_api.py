import pytest
from httpx import ASGITransport, AsyncClient


@pytest.fixture
async def client(tmp_path, monkeypatch):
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
            yield c


@pytest.mark.asyncio
async def test_vapid_public_endpoint(client):
    r = await client.get("/api/webpush/vapid-public")
    assert r.status_code == 200
    assert "key" in r.json()
    assert len(r.json()["key"]) > 50


@pytest.mark.asyncio
async def test_subscribe_and_unsubscribe(client):
    body = {
        "endpoint": "https://push.example/abc",
        "keys": {"p256dh": "BPUBK", "auth": "AUTHK"},
    }
    r = await client.post("/api/webpush/subscribe", json=body)
    assert r.status_code == 200
    assert r.json() == {"ok": True}

    r2 = await client.post("/api/webpush/subscribe", json=body)
    assert r2.status_code == 200

    r3 = await client.request("DELETE", "/api/webpush/subscribe",
                              json={"endpoint": body["endpoint"]})
    assert r3.status_code == 200
    assert r3.json() == {"ok": True}


@pytest.mark.asyncio
async def test_subscribe_rejects_missing_keys(client):
    r = await client.post("/api/webpush/subscribe", json={"endpoint": "x"})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_test_endpoint_returns_count(client, monkeypatch):
    body = {
        "endpoint": "https://push.example/t",
        "keys": {"p256dh": "BPUBK", "auth": "AUTHK"},
    }
    await client.post("/api/webpush/subscribe", json=body)

    sent: list[dict] = []
    from app.webpush import sender
    async def fake_send_to_all(payload):
        sent.append(payload)
        return {"sent": 1, "removed": 0}
    monkeypatch.setattr(sender, "send_to_all", fake_send_to_all)

    r = await client.post("/api/webpush/test")
    assert r.status_code == 200
    assert r.json()["sent"] == 1
    assert sent[0]["title"].startswith("Test")


@pytest.mark.asyncio
async def test_test_endpoint_returns_subscription_count(client, tmp_db):
    r = await client.post("/api/webpush/test")
    assert r.status_code == 200
    body = r.json()
    assert "subscription_count" in body
    assert body["subscription_count"] == 0
    assert body["sent"] == 0
    assert body["removed"] == 0
