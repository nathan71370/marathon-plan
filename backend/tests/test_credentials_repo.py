import pytest
from cryptography.fernet import Fernet

from app import crypto
from app.repositories import credentials as repo


@pytest.fixture(autouse=True)
def _set_key(monkeypatch):
    monkeypatch.setattr(crypto.settings, "encryption_key", Fernet.generate_key().decode())


@pytest.mark.asyncio
async def test_save_and_load(tmp_db):
    await repo.save("me@example.com", "hunter2")
    got = await repo.load()
    assert got == ("me@example.com", "hunter2")


@pytest.mark.asyncio
async def test_save_is_upsert(tmp_db):
    await repo.save("a@ex.com", "pw1")
    await repo.save("b@ex.com", "pw2")
    got = await repo.load()
    assert got == ("b@ex.com", "pw2")


@pytest.mark.asyncio
async def test_load_returns_none_when_absent(tmp_db):
    assert await repo.load() is None


@pytest.mark.asyncio
async def test_clear(tmp_db):
    await repo.save("a@ex.com", "pw1")
    await repo.clear()
    assert await repo.load() is None
