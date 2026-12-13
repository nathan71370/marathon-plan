"""Pull activities from Garmin, persist them, then match them with the plan.

Flow:
1. Ask the adapter for the most recent running activities, a page at a time,
   going back until a page holds something already known (or predates the
   plan): a few days without the app running lose nothing.
2. Skip what is already in the database, what predates the plan (decided from
   the list, before any download) and what Garmin has not finished processing
   (no distance or duration yet: it is taken on a later pull).
3. For each new one: fetch detail + splits + hr_zones + FIT blob, parse,
   compute the drift, insert unmatched.
4. Run the matching (`reconcile`) over every activity still without a
   session: the new ones, and older ones a moved session now fits.
5. Stamp `settings.last_pull_at` on every invocation.

A failing list call is retried once after rebuilding the Garmin session
(tokens on disk, then the saved credentials).

Concurrency: a module-level asyncio.Lock serialises the entire pull.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import structlog

from app.db import connect
from app.garmin import adapter as garmin_adapter
from app.garmin import fit_reader
from app.garmin.activity_parser import parse_activity
from app.garmin.hr_drift import compute_hr_drift
from app.garmin.reconcile import load_zones, reconcile
from app.repositories import activities as acts_repo
from app.repositories.plans import get_plan_start_date
from app.services import zones as zones_service

log = structlog.get_logger()
_lock = asyncio.Lock()


async def _stamp_last_pull_at() -> None:
    """Upsert so we self-heal if the settings row is ever missing."""
    now = datetime.now(timezone.utc).isoformat()
    async with connect() as c:
        await c.execute(
            """
            INSERT INTO settings(key, value) VALUES ('last_pull_at', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (now,),
        )
        await c.commit()


async def pull_activities() -> dict:
    """Single pull pass. Returns `{fetched, matched, skipped}`."""
    async with _lock:
        return await _pull_locked()


# --- per-call timeouts (seconds) ------------------------------------------
# Each adapter call is wrapped so a single stuck request can't block the
# 15-min scheduler cadence.
_TIMEOUT_LIST_S = 20.0
_TIMEOUT_DETAIL_S = 20.0
_TIMEOUT_FIT_S = 45.0


async def _to_thread_with_timeout(fn, *args, timeout: float, **kwargs):
    """Run `fn` in a worker thread, bounded by `timeout` seconds.

    Raises `asyncio.TimeoutError` on timeout (caller decides how to handle).
    """
    return await asyncio.wait_for(
        asyncio.to_thread(fn, *args, **kwargs), timeout=timeout
    )


PAGE_SIZE = 20
MAX_PAGES = 10


def _listed_day(item: dict) -> str | None:
    """The local day (YYYY-MM-DD) of an item of Garmin's activity list."""
    raw = item.get("startTimeLocal") or item.get("startTimeGMT")
    return raw[:10] if isinstance(raw, str) and len(raw) >= 10 else None


async def _process_one(adapter, gid: str, zones: dict[str, dict]) -> bool:
    """Fetch + parse + persist a single Garmin activity, unmatched.

    Returns whether it was stored. Per-activity failures are logged and
    swallowed: the activity is not stored, so the next pull tries it again.
    """
    try:
        detail = await _to_thread_with_timeout(
            adapter.get_activity_details, gid, timeout=_TIMEOUT_DETAIL_S
        )
        splits = await _to_thread_with_timeout(
            adapter.get_activity_splits, gid, timeout=_TIMEOUT_DETAIL_S
        )
        hr_zones = await _to_thread_with_timeout(
            adapter.get_activity_hr_in_timezones, gid, timeout=_TIMEOUT_DETAIL_S
        )
    except Exception as e:
        log.warning("pull.activity_fetch_failed", activity_id=gid, error=str(e))
        return False

    activity = parse_activity(
        activity_id=gid, detail=detail, splits=splits, hr_zones=hr_zones,
    )
    if activity.distance_m <= 0 or activity.duration_s <= 0:
        # Garmin lists an activity before its summary is ready.
        log.info("pull.incomplete_skip", activity_id=gid)
        return False

    try:
        fit_blob = await _to_thread_with_timeout(
            adapter.download_activity_fit, gid, timeout=_TIMEOUT_FIT_S
        )
    except Exception as e:
        log.info("pull.fit_download_failed", activity_id=gid, error=str(e))
        fit_blob = b""

    if fit_blob:
        samples = fit_reader.extract_hr_samples(fit_blob)
        if samples:
            activity.hr_zones_plan = zones_service.bucket_hr_samples(
                samples, zones or {}
            )
    activity.hr_drift_pct = compute_hr_drift(activity.splits)

    await acts_repo.insert(activity, raw_fit_blob=fit_blob or None)
    return True


async def _list_page(adapter, page: int) -> list[dict]:
    items = await _to_thread_with_timeout(
        adapter.list_recent_running,
        limit=PAGE_SIZE, start=page * PAGE_SIZE, timeout=_TIMEOUT_LIST_S,
    )
    return [i for i in (items or []) if isinstance(i, dict)]


async def _pull_locked() -> dict:
    try:
        adapter = await garmin_adapter.get_adapter()
    except garmin_adapter.NotAuthenticatedError:
        log.info("pull.skipped", reason="not_authenticated")
        return {"fetched": 0, "matched": 0, "skipped": 0}

    fetched = 0
    skipped = 0
    matched = 0
    zones = await load_zones()
    plan_start = await get_plan_start_date()
    seen: set[str] = set()

    try:
        for page in range(MAX_PAGES):
            try:
                items = await _list_page(adapter, page)
            except Exception as e:
                log.warning("pull.list_failed", page=page, error=str(e))
                if page > 0:
                    break
                # The session may have died: rebuild it from the tokens on
                # disk, then from the saved login, and try again.
                items = None
                for how in ({"refresh": True}, {"relogin": True}):
                    try:
                        adapter = await garmin_adapter.get_adapter(**how)
                        items = await _list_page(adapter, page)
                        break
                    except Exception as e2:
                        log.warning("pull.list_retry_failed", how=next(iter(how)),
                                    error=str(e2)[:200])
                if items is None:
                    break

            reached_known = False
            reached_pre_plan = False
            new_on_page = 0
            for item in items:
                gid_raw = item.get("activityId")
                if gid_raw is None:
                    continue
                gid = str(gid_raw)
                if gid in seen:
                    continue
                seen.add(gid)
                new_on_page += 1
                if await acts_repo.exists(gid):
                    skipped += 1
                    reached_known = True
                    continue
                day = _listed_day(item)
                if plan_start is not None and day is not None and day < plan_start:
                    reached_pre_plan = True
                    log.info("pull.pre_plan_skip", activity_id=gid, activity_date=day)
                    continue
                if await _process_one(adapter, gid, zones):
                    fetched += 1

            # Older pages are worth reading only while everything is news.
            if (
                len(items) < PAGE_SIZE or new_on_page == 0
                or reached_known or reached_pre_plan
            ):
                break

        matched = (await reconcile())["matched"]
    finally:
        # Stamp even on partial failure — the UI must reflect the attempt.
        await _stamp_last_pull_at()

    log.info("pull.ok", fetched=fetched, matched=matched, skipped=skipped)
    return {"fetched": fetched, "matched": matched, "skipped": skipped}
