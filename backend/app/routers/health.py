import aiosqlite
from fastapi import APIRouter

from app.db import connect
from app.garmin.state import garmin_state

router = APIRouter(tags=["health"])

_STATE_TO_GARMIN_FIELD = {
    "idle": "unauthenticated",
    "logging_in": "logging_in",
    "awaiting_mfa": "mfa_pending",
    "ok": "ok",
    "error": "error",
}


async def _read_last_pull_at() -> str | None:
    """Read `settings.last_pull_at`. Returns None if unset/empty.

    Defensive: a DB hiccup during a health probe should not 500.
    """
    try:
        async with connect() as c:
            row = await (await c.execute(
                "SELECT value FROM settings WHERE key='last_pull_at'"
            )).fetchone()
    except (aiosqlite.Error, OSError):
        # Narrow enough to cover realistic DB failures (locked, missing file,
        # I/O) without masking programming errors during refactors.
        return None
    if row is None or not row[0]:
        return None
    return row[0]


@router.get("/api/health")
async def health() -> dict:
    body: dict = {
        "db": "ok",
        "garmin": _STATE_TO_GARMIN_FIELD[garmin_state.state],
        "version": "0.1.0",
        "last_pull_at": await _read_last_pull_at(),
    }
    if garmin_state.garmin_display_name:
        body["garmin_display_name"] = garmin_state.garmin_display_name
    return body
