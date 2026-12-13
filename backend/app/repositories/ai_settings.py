"""The account's AI key and options. The key is stored encrypted and never
leaves the server: readers get its last four characters only."""
from __future__ import annotations

from dataclasses import dataclass

from cryptography.fernet import InvalidToken

from app import crypto
from app.db import connect


@dataclass(frozen=True)
class AiSettings:
    provider: str
    key_last4: str
    base_url: str | None
    model: str | None


class UnreadableKeyError(RuntimeError):
    """The saved key cannot be decrypted (the server's encryption key changed)."""


async def get() -> AiSettings | None:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT provider, key_last4, base_url, model FROM ai_settings WHERE id = 1"
        )).fetchone()
    if row is None:
        return None
    return AiSettings(row["provider"], row["key_last4"], row["base_url"], row["model"])


async def load_key() -> str | None:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT key_encrypted FROM ai_settings WHERE id = 1"
        )).fetchone()
    if row is None:
        return None
    try:
        return crypto.decrypt(row[0])
    except (InvalidToken, RuntimeError, ValueError) as e:
        raise UnreadableKeyError("unreadable_key") from e


async def save_key(api_key: str, provider: str) -> None:
    blob = crypto.encrypt(api_key)
    async with connect() as c:
        await c.execute(
            "INSERT INTO ai_settings (id, provider, key_encrypted, key_last4) "
            "VALUES (1, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET provider = excluded.provider, "
            "  key_encrypted = excluded.key_encrypted, key_last4 = excluded.key_last4, "
            "  updated_at = datetime('now')",
            (provider, blob, api_key[-4:]),
        )
        await c.commit()


async def save_options(base_url: str | None, model: str | None) -> None:
    async with connect() as c:
        await c.execute(
            "UPDATE ai_settings SET base_url = ?, model = ?, updated_at = datetime('now') "
            "WHERE id = 1",
            (base_url, model),
        )
        await c.commit()


async def clear() -> None:
    async with connect() as c:
        await c.execute("DELETE FROM ai_settings WHERE id = 1")
        await c.commit()
