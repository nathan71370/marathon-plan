"""APScheduler wrapper that calls pull_activities on a fixed cadence.

- Interval is read from settings table key `polling_interval_minutes` at
  start(). Changing it requires a restart (acceptable for this phase;
  a live-reload hook can land in phase 5).
- Concurrency: `max_instances=1` + `coalesce=True`. If a pull outruns the
  interval (say 25 min on a 15-min tick), the next scheduled fire is
  *dropped* (not queued) and the job resumes at the following tick.
  `coalesce` collapses missed fires into one if APScheduler itself was
  paused/asleep. Net effect: we never pound Garmin with back-to-back
  pulls just because the previous one was slow.
- Start gated by `settings.scheduler_enabled` — tests set this to False.
- `tick_now()` is the sanctioned manual-trigger entry (used by
  `/api/garmin/pull-activities` in Task 11). It bypasses APScheduler
  entirely but still goes through `pull_activities`'s module-level Lock,
  so manual triggers and scheduled ticks serialise correctly.
"""
from __future__ import annotations

from apscheduler.jobstores.base import JobLookupError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
import structlog
from zoneinfo import ZoneInfo

from app.db import connect
from app.garmin.pull import pull_activities
from app.settings import settings as app_settings
from app.webpush.recap import morning_recap_job

log = structlog.get_logger()

DEFAULT_INTERVAL_MINUTES = 15


async def _read_interval_minutes() -> int:
    """Read polling interval from settings; default to 15 on any anomaly.

    Defensive: a DB lock or missing table during startup should not crash
    the app — fall back to default and let the runtime self-heal on the
    next tick.
    """
    try:
        async with connect() as c:
            row = await (await c.execute(
                "SELECT value FROM settings WHERE key='polling_interval_minutes'"
            )).fetchone()
    except Exception as e:
        log.warning("scheduler.interval_read_failed", error=str(e))
        return DEFAULT_INTERVAL_MINUTES
    if row is None:
        return DEFAULT_INTERVAL_MINUTES
    try:
        n = int(row[0])
    except (TypeError, ValueError):
        return DEFAULT_INTERVAL_MINUTES
    return max(1, n)


class PullScheduler:
    """Single-job APScheduler that calls pull_activities on a cadence."""

    _JOB_ID = "garmin-pull"
    _RECAP_JOB_ID = "morning-recap"

    def __init__(self) -> None:
        self._scheduler = AsyncIOScheduler()
        self._interval_minutes = DEFAULT_INTERVAL_MINUTES

    @property
    def current_interval_minutes(self) -> int:
        return self._interval_minutes

    async def start(self) -> None:
        """Idempotent: safe to call twice. Subsequent calls are no-ops."""
        if self._scheduler.running:
            return
        self._interval_minutes = await _read_interval_minutes()
        self._scheduler.add_job(
            pull_activities,
            trigger=IntervalTrigger(minutes=self._interval_minutes),
            id=self._JOB_ID,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        self._scheduler.start()
        log.info("scheduler.started", interval_minutes=self._interval_minutes)

    async def stop(self) -> None:
        """Idempotent: safe to call twice."""
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)
            log.info("scheduler.stopped")

    async def tick_now(self) -> dict[str, int]:
        """Manual-trigger pull. Returns `{fetched, matched, skipped}`.

        Sanctioned entry point for `/api/garmin/pull-activities`. Bypasses
        APScheduler's `max_instances` gate, but still serialises via
        `pull_activities`'s module-level asyncio.Lock.
        """
        return await pull_activities()

    async def schedule_morning_recap(self, time_hhmm: str) -> None:
        """Register/replace the morning recap cron job. `time_hhmm` = 'HH:MM' local tz."""
        if not self._scheduler.running:
            return
        hour_s, minute_s = time_hhmm.split(":", 1)
        self._scheduler.add_job(
            morning_recap_job,
            trigger=CronTrigger(
                hour=int(hour_s), minute=int(minute_s),
                timezone=ZoneInfo(app_settings.tz),
            ),
            id=self._RECAP_JOB_ID,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        log.info("scheduler.recap_scheduled", time=time_hhmm)

    async def unschedule_morning_recap(self) -> None:
        if not self._scheduler.running:
            return
        try:
            self._scheduler.remove_job(self._RECAP_JOB_ID)
            log.info("scheduler.recap_unscheduled")
        except JobLookupError:
            pass


_singleton: PullScheduler | None = None


def get_scheduler() -> PullScheduler:
    """Module-level singleton so the router and lifespan share instance."""
    global _singleton
    if _singleton is None:
        _singleton = PullScheduler()
    return _singleton
