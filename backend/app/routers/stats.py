"""Routes: /api/stats/*."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query

from app.services import estimate
from app.services import stats as svc
from app.settings import settings

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("/weekly")
async def get_weekly(weeks: int = Query(default=8, ge=1, le=52)) -> list[dict]:
    return list(await svc.weekly_stats(weeks))


@router.get("/trends")
async def get_trends() -> dict:
    return dict(await svc.trends())


@router.get("/by-phase")
async def get_by_phase() -> list[dict]:
    return list(await svc.by_phase())


@router.get("/race-estimate")
async def get_race_estimate() -> dict:
    """The race time the recent key sessions point to, now and week by week."""
    return await estimate.race_estimate(datetime.now(ZoneInfo(settings.tz)).date())
