# backend/app/main.py
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth import AuthMiddleware
from app.db import init_db
from app.logging_conf import configure_logging, log
from app.routers import activities as activities_router
from app.routers import admin as admin_router
from app.routers import ai as ai_router
from app.routers import config as config_router
from app.routers import garmin as garmin_router
from app.routers import health
from app.routers import ics as ics_router
from app.routers import plan as plan_router
from app.routers import settings as settings_router
from app.routers import stats as stats_router
from app.routers import webpush as webpush_router
from app.routers import workouts as workouts_router
from app.settings import settings
from app.static_files import mount_frontend


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging(settings.log_level)
    from app.settings import ensure_secrets
    ensure_secrets()
    await init_db()
    # Phase 5 — generate VAPID keypair on first start
    try:
        from app.webpush.vapid import ensure_vapid_keys
        await ensure_vapid_keys()
    except Exception as e:
        log.warning("startup.vapid_init_failed", error=str(e))
    # Best-effort Garmin session resume from persisted DI tokens so that
    # /api/health correctly reports `ok` (with display_name) after a
    # server restart — otherwise garmin_state stays idle until the user
    # manually triggers a sync/push.
    try:
        from app.garmin import adapter as garmin_adapter
        await garmin_adapter.resume_if_possible()
    except Exception as e:
        log.info("startup.garmin_resume_failed", error=str(e))

    scheduler = None
    if settings.scheduler_enabled:
        from app.scheduler import get_scheduler
        scheduler = get_scheduler()
        await scheduler.start()
        # Phase 5 — wire morning recap based on persisted settings
        from app.db import connect
        async with connect() as c:
            enabled_row = await (await c.execute(
                "SELECT value FROM settings WHERE key='morning_recap_enabled'"
            )).fetchone()
            time_row = await (await c.execute(
                "SELECT value FROM settings WHERE key='morning_recap_time'"
            )).fetchone()
        enabled = bool(enabled_row and enabled_row["value"] == "true")
        recap_time = time_row["value"] if time_row else "07:00"
        if enabled:
            await scheduler.schedule_morning_recap(recap_time)

    log.info(
        "startup",
        db=str(settings.db_path),
        auth_enabled=settings.auth_enabled,
    )
    yield
    if scheduler is not None:
        await scheduler.stop()
    log.info("shutdown")


def create_app() -> FastAPI:
    app = FastAPI(title="Marathon API", version="0.2.0", lifespan=lifespan)
    app.add_middleware(AuthMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173"],   # dev frontend
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(config_router.router)
    app.include_router(admin_router.router)
    app.include_router(plan_router.router)
    app.include_router(workouts_router.router)
    app.include_router(workouts_router.plan_actions)  # /api/plan/reset-all
    app.include_router(ics_router.router)
    app.include_router(settings_router.router)
    app.include_router(stats_router.router)
    app.include_router(garmin_router.router)
    app.include_router(activities_router.router)
    app.include_router(webpush_router.router)
    app.include_router(ai_router.router)
    mount_frontend(app)
    return app


app = create_app()
