"""The API serves the built frontend (single image)."""
from httpx import ASGITransport, AsyncClient

from app import settings as settings_module
from app.main import create_app


async def test_frontend_is_served_with_spa_fallback(tmp_db, tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<html>app</html>")
    (tmp_path / "_app" / "immutable").mkdir(parents=True)
    (tmp_path / "_app" / "immutable" / "a.js").write_text("js")
    (tmp_path / "manifest.webmanifest").write_text("{}")
    secret = tmp_path.parent / "secret.txt"
    secret.write_text("no")
    monkeypatch.setattr(settings_module.settings, "static_dir", tmp_path)
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.get("/")
        assert r.status_code == 200 and "app" in r.text
        assert r.headers["cache-control"] == "no-cache"
        # a client-side route gets the app
        r = await c.get("/plan/week/3")
        assert r.status_code == 200 and "app" in r.text
        r = await c.get("/_app/immutable/a.js")
        assert r.text == "js" and "immutable" in r.headers["cache-control"]
        r = await c.get("/manifest.webmanifest")
        assert r.headers["cache-control"] == "no-cache"
        # the API keeps its own answers
        assert (await c.get("/api/health")).json()["db"] == "ok"
        assert (await c.get("/api/nope")).status_code == 404
        # nothing outside the build
        r = await c.get("/%2e%2e/secret.txt")
        assert "no" != r.text


async def test_api_only_without_a_build(client):
    assert (await client.get("/")).status_code == 404
