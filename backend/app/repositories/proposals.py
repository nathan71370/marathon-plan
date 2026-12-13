"""Recalculation proposals: what the AI coach suggested, and what was applied."""
from __future__ import annotations

import json

from app.db import connect

PUBLIC_COLUMNS = (
    "id, status, created_at, applied_at, model, note, summary, error_code, changes_json"
)


def _public(row) -> dict:
    return {
        "id": row["id"],
        "status": row["status"],
        "created_at": row["created_at"],
        "applied_at": row["applied_at"],
        "model": row["model"],
        "note": row["note"],
        "summary": row["summary"],
        "error_code": row["error_code"],
        "changes": json.loads(row["changes_json"] or "[]"),
    }


async def create_running(note: str | None, lang: str, model: str | None) -> dict:
    async with connect() as c:
        cur = await c.execute(
            "INSERT INTO plan_proposals (status, note, lang, model) "
            "VALUES ('running', ?, ?, ?)",
            (note, lang, model),
        )
        await c.commit()
        proposal_id = cur.lastrowid
    result = await get(proposal_id)
    assert result is not None
    return result


async def get(proposal_id: int) -> dict | None:
    async with connect() as c:
        row = await (await c.execute(
            f"SELECT {PUBLIC_COLUMNS} FROM plan_proposals WHERE id = ?", (proposal_id,)
        )).fetchone()
    return _public(row) if row else None


async def latest() -> dict | None:
    """The most recent proposal that still matters (a discarded one is gone)."""
    async with connect() as c:
        row = await (await c.execute(
            f"SELECT {PUBLIC_COLUMNS} FROM plan_proposals "
            "WHERE status != 'discarded' ORDER BY id DESC LIMIT 1"
        )).fetchone()
    return _public(row) if row else None


async def has_running() -> bool:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT 1 FROM plan_proposals WHERE status = 'running' LIMIT 1"
        )).fetchone()
    return row is not None


async def set_ready(proposal_id: int, summary: str, changes: list[dict]) -> None:
    async with connect() as c:
        await c.execute(
            "UPDATE plan_proposals SET status = 'ready', summary = ?, changes_json = ? "
            "WHERE id = ? AND status = 'running'",
            (summary, json.dumps(changes, ensure_ascii=False), proposal_id),
        )
        await c.commit()


async def set_failed(proposal_id: int, error_code: str) -> None:
    async with connect() as c:
        await c.execute(
            "UPDATE plan_proposals SET status = 'failed', error_code = ? "
            "WHERE id = ? AND status = 'running'",
            (error_code, proposal_id),
        )
        await c.commit()


async def set_status(proposal_id: int, status: str) -> None:
    async with connect() as c:
        await c.execute(
            "UPDATE plan_proposals SET status = ? WHERE id = ?", (status, proposal_id)
        )
        await c.commit()


async def applied_snapshot(proposal_id: int) -> list[dict]:
    async with connect() as c:
        row = await (await c.execute(
            "SELECT applied_json FROM plan_proposals WHERE id = ?", (proposal_id,)
        )).fetchone()
    return json.loads(row["applied_json"]) if row and row["applied_json"] else []
