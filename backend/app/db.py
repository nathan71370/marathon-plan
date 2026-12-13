# backend/app/db.py
from datetime import datetime

import aiosqlite
from contextlib import asynccontextmanager
from pathlib import Path
from app.settings import settings
from app.util.dates import local_date_of

SCHEMA_FILE = Path(__file__).parent / "schema.sql"

async def _ensure_phase6_columns(conn) -> None:
    """Add hr_zones_plan_json if missing — idempotent guard for existing DBs."""
    rows = await (await conn.execute("PRAGMA table_info(activities)")).fetchall()
    cols = {r[1] for r in rows}
    if "hr_zones_plan_json" not in cols:
        await conn.execute("ALTER TABLE activities ADD COLUMN hr_zones_plan_json TEXT")
        await conn.commit()


async def _ensure_matching_columns(conn) -> None:
    """Add `local_date` / `match_source` to databases created before them, and
    fill them for the activities already there."""
    rows = await (await conn.execute("PRAGMA table_info(activities)")).fetchall()
    cols = {r[1] for r in rows}
    if "local_date" not in cols:
        await conn.execute("ALTER TABLE activities ADD COLUMN local_date TEXT")
    if "match_source" not in cols:
        await conn.execute("ALTER TABLE activities ADD COLUMN match_source TEXT")
        # Links made before the column existed are kept as automatic ones.
        await conn.execute(
            "UPDATE activities SET match_source = 'auto' WHERE workout_id IS NOT NULL"
        )
    missing = await (await conn.execute(
        "SELECT id, start_time FROM activities WHERE local_date IS NULL"
    )).fetchall()
    for activity_id, start_time in missing:
        try:
            local = local_date_of(datetime.fromisoformat(start_time))
        except ValueError:
            continue
        await conn.execute(
            "UPDATE activities SET local_date = ? WHERE id = ?",
            (local.isoformat(), activity_id),
        )
    # A recalculation cut short by a restart can never finish.
    await conn.execute(
        "UPDATE plan_proposals SET status = 'failed', error_code = 'unreachable' "
        "WHERE status = 'running'"
    )
    await conn.commit()


async def init_db(db_path: Path | None = None) -> None:
    """Create the file and run the schema. Safe to run again."""
    path = db_path or settings.db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(path) as conn:
        await conn.executescript(SCHEMA_FILE.read_text())
        await _ensure_phase6_columns(conn)
        await _ensure_matching_columns(conn)
        for key, value in [
            ("polling_interval_minutes", "15"),
            ("last_pull_at", ""),
            # Phase 5 — morning recap notif
            ("morning_recap_time", "07:00"),
            ("morning_recap_enabled", "true"),
            ("morning_recap_days", "1,2,3,4,5,6,7"),
        ]:
            await conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                (key, value),
            )
        await conn.commit()

@asynccontextmanager
async def connect(db_path: Path | None = None):
    path = db_path or settings.db_path
    async with aiosqlite.connect(path) as conn:
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA foreign_keys = ON")
        yield conn
