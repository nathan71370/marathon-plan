"""Morning recap builder + scheduler job."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import structlog

from app.db import connect
from app.settings import settings as app_settings
from app.webpush import sender

log = structlog.get_logger()

FR_DAYS = {1: "Lundi", 2: "Mardi", 3: "Mercredi", 4: "Jeudi",
           5: "Vendredi", 6: "Samedi", 7: "Dimanche"}

KIND_LABELS = {
    "easy": "Footing",
    "long_run": "Long Run",
    "intervals": "Séance",
    "tempo": "Tempo",
    "race_specific": "Spécifique course",
    "footing_souple": "Footing souple",
    "race": "Course",
    "tuneup_race": "Course de préparation",
}


async def _get_today_workout() -> dict | None:
    today = datetime.now(ZoneInfo(app_settings.tz)).date()
    async with connect() as c:
        row = await (await c.execute(
            "SELECT id, kind, distance_km, description, day_of_week FROM workouts WHERE date=?",
            (today.isoformat(),),
        )).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "kind": row["kind"],
        "distance_km": row["distance_km"],
        "description": row["description"],
        "day_label": FR_DAYS.get(row["day_of_week"], ""),
    }


async def _read_all_recap_settings() -> dict[str, str]:
    async with connect() as c:
        rows = await (await c.execute(
            "SELECT key, value FROM settings WHERE key IN "
            "('morning_recap_enabled','morning_recap_time','morning_recap_days')"
        )).fetchall()
    return {r["key"]: r["value"] for r in rows}


def should_run_today(recap_settings: dict[str, str], weekday: int) -> bool:
    """`weekday` is 1=Monday..7=Sunday."""
    if recap_settings.get("morning_recap_enabled", "true") != "true":
        return False
    raw = recap_settings.get("morning_recap_days", "1,2,3,4,5,6,7")
    try:
        active = {int(x) for x in raw.split(",") if x.strip()}
    except ValueError:
        return False
    return weekday in active


async def build_recap_payload() -> dict | None:
    """Build the notif payload for today. Returns None if no notif should fire."""
    wk = await _get_today_workout()
    if wk is None or wk["kind"] == "rest":
        return None
    kind_label = KIND_LABELS.get(wk["kind"], wk["kind"])
    km = wk["distance_km"]
    title_parts = [wk["day_label"], kind_label]
    if km:
        title_parts.append(f"{km:g} km")
    title = " · ".join(p for p in title_parts if p)
    body = wk["description"].split("\n")[0][:140]
    return {
        "title": title,
        "body": body,
        "icon": "/icons/icon-192.png",
        "tag": "daily-workout",
        "data": {"workout_id": wk["id"]},
    }


async def morning_recap_job() -> None:
    """APScheduler cron job. Checks toggle + day filter, builds payload, sends."""
    now = datetime.now(ZoneInfo(app_settings.tz))
    weekday = now.isoweekday()
    cfg = await _read_all_recap_settings()
    if not should_run_today(cfg, weekday):
        log.info("morning_recap.skipped", reason="disabled_or_day_filter", weekday=weekday)
        return
    payload = await build_recap_payload()
    if payload is None:
        log.info("morning_recap.skipped", reason="rest_or_no_workout")
        return
    result = await sender.send_to_all(payload)
    log.info("morning_recap.sent", sent=result["sent"], removed=result["removed"])
