import base64

import pytest

from app.crypto import encrypt
from app.db import init_db
from app.webpush.vapid import (
    ensure_vapid_keys,
    get_private_key_b64url,
    get_public_key,
)


@pytest.mark.asyncio
async def test_ensure_generates_keys_once(tmp_path, monkeypatch):
    from app.settings import settings as s
    monkeypatch.setattr(s, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(s, "encryption_key", "7tLKEI6iOe2RtG6yV5NrSujMvpXCvxhU0Q3QMzfFVYw=")
    await init_db()

    pub1 = await ensure_vapid_keys()
    pub2 = await ensure_vapid_keys()
    assert pub1 == pub2
    assert isinstance(pub1, str)
    assert "=" not in pub1
    assert "+" not in pub1 and "/" not in pub1
    assert 80 <= len(pub1) <= 90


@pytest.mark.asyncio
async def test_private_key_is_raw_b64url_32_bytes(tmp_path, monkeypatch):
    from app.settings import settings as s
    monkeypatch.setattr(s, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(s, "encryption_key", "7tLKEI6iOe2RtG6yV5NrSujMvpXCvxhU0Q3QMzfFVYw=")
    await init_db()
    await ensure_vapid_keys()

    priv = await get_private_key_b64url()
    # base64url no padding, ~43 chars for 32 bytes
    assert "=" not in priv
    assert "+" not in priv and "/" not in priv
    # Decodable and exactly 32 bytes
    raw = base64.urlsafe_b64decode(priv + "=" * (-len(priv) % 4))
    assert len(raw) == 32


@pytest.mark.asyncio
async def test_get_public_key_before_ensure_returns_none(tmp_path, monkeypatch):
    from app.settings import settings as s
    monkeypatch.setattr(s, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(s, "encryption_key", "7tLKEI6iOe2RtG6yV5NrSujMvpXCvxhU0Q3QMzfFVYw=")
    await init_db()
    assert await get_public_key() is None


@pytest.mark.asyncio
async def test_ensure_regenerates_if_private_missing(tmp_path, monkeypatch):
    """If vapid_public exists but vapid_private is missing (crash mid-write),
    a subsequent ensure_vapid_keys() must repair the pair, not return the stale public."""
    from app.settings import settings as s
    monkeypatch.setattr(s, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(s, "encryption_key", "7tLKEI6iOe2RtG6yV5NrSujMvpXCvxhU0Q3QMzfFVYw=")
    await init_db()
    await ensure_vapid_keys()

    from app.db import connect
    async with connect() as c:
        await c.execute("DELETE FROM settings WHERE key='vapid_private'")
        await c.commit()

    pub_after = await ensure_vapid_keys()
    priv = await get_private_key_b64url()
    raw = base64.urlsafe_b64decode(priv + "=" * (-len(priv) % 4))
    assert len(raw) == 32
    assert isinstance(pub_after, str)


@pytest.mark.asyncio
async def test_ensure_migrates_legacy_pem_in_place(tmp_path, monkeypatch):
    """Legacy DBs store a PKCS8 PEM. ensure_vapid_keys must rewrite the stored
    value as the raw 32-byte base64url scalar WITHOUT changing the keypair."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    from app.db import connect
    from app.settings import settings as s
    from app.webpush.vapid import _b64url_nopad, _pub_b64url_from_key

    monkeypatch.setattr(s, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(s, "encryption_key", "7tLKEI6iOe2RtG6yV5NrSujMvpXCvxhU0Q3QMzfFVYw=")
    await init_db()

    # Seed the DB the way the old code did: PKCS8 PEM, encrypted, b64-wrapped.
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    expected_pub = _pub_b64url_from_key(key)
    expected_priv_raw_b64 = _b64url_nopad(
        key.private_numbers().private_value.to_bytes(32, "big")
    )

    async with connect() as c:
        await c.execute(
            "INSERT INTO settings(key, value) VALUES ('vapid_public', ?)",
            (expected_pub,),
        )
        await c.execute(
            "INSERT INTO settings(key, value) VALUES ('vapid_private', ?)",
            (base64.b64encode(encrypt(pem)).decode("ascii"),),
        )
        await c.commit()

    # Trigger migration via ensure_vapid_keys.
    pub = await ensure_vapid_keys()
    assert pub == expected_pub, "keypair must be preserved across migration"
    priv = await get_private_key_b64url()
    assert priv == expected_priv_raw_b64
