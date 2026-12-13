"""Push subscriptions repository."""
from __future__ import annotations

from datetime import datetime

from app.db import connect
from app.models.push import PushSubscription


def _row_to_sub(row) -> PushSubscription:
    def _dt(v):
        return datetime.fromisoformat(v) if v else None

    return PushSubscription(
        endpoint=row["endpoint"],
        p256dh=row["p256dh"],
        auth=row["auth"],
        user_agent=row["user_agent"],
        created_at=_dt(row["created_at"]),
        last_sent_at=_dt(row["last_sent_at"]),
        last_error=row["last_error"],
    )


async def upsert(sub: PushSubscription) -> None:
    async with connect() as c:
        await c.execute(
            """
            INSERT INTO push_subscriptions(endpoint, p256dh, auth, user_agent)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(endpoint) DO UPDATE SET
                p256dh=excluded.p256dh,
                auth=excluded.auth,
                user_agent=excluded.user_agent
            """,
            (sub.endpoint, sub.p256dh, sub.auth, sub.user_agent),
        )
        await c.commit()


async def delete_by_endpoint(endpoint: str) -> bool:
    async with connect() as c:
        cur = await c.execute(
            "DELETE FROM push_subscriptions WHERE endpoint=?", (endpoint,)
        )
        await c.commit()
        return cur.rowcount > 0


async def list_all() -> list[PushSubscription]:
    async with connect() as c:
        rows = await (await c.execute(
            "SELECT * FROM push_subscriptions ORDER BY created_at"
        )).fetchall()
    return [_row_to_sub(r) for r in rows]


async def record_error(endpoint: str, error: str) -> None:
    async with connect() as c:
        await c.execute(
            "UPDATE push_subscriptions SET last_error=? WHERE endpoint=?",
            (error, endpoint),
        )
        await c.commit()


async def record_success(endpoint: str) -> None:
    async with connect() as c:
        await c.execute(
            "UPDATE push_subscriptions SET last_sent_at=datetime('now'), last_error=NULL "
            "WHERE endpoint=?",
            (endpoint,),
        )
        await c.commit()


async def count() -> int:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT COUNT(*) AS n FROM push_subscriptions"
        )).fetchone()
    return int(row["n"])
