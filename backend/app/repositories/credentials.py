from app import crypto
from app.db import connect


async def save(email: str, password: str) -> None:
    e_email = crypto.encrypt(email)
    e_pwd = crypto.encrypt(password)
    async with connect() as c:
        await c.execute(
            "INSERT INTO credentials (id, garmin_email_encrypted, garmin_password_encrypted) "
            "VALUES (1, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET "
            "  garmin_email_encrypted = excluded.garmin_email_encrypted, "
            "  garmin_password_encrypted = excluded.garmin_password_encrypted, "
            "  updated_at = datetime('now')",
            (e_email, e_pwd),
        )
        await c.commit()


async def load() -> tuple[str, str] | None:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT garmin_email_encrypted, garmin_password_encrypted FROM credentials WHERE id = 1"
        )).fetchone()
    if not row:
        return None
    return crypto.decrypt(row[0]), crypto.decrypt(row[1])


async def clear() -> None:
    async with connect() as c:
        await c.execute("DELETE FROM credentials WHERE id = 1")
        await c.commit()
