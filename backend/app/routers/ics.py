# backend/app/routers/ics.py
"""GET /api/ics/plan.ics — token-authenticated iCalendar feed."""
import hmac

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse, Response

from app.db import connect
from app.ics_builder import build_calendar
from app.repositories import plans, weeks, workouts
from app.settings import settings

router = APIRouter(prefix="/api/ics", tags=["ics"])


@router.get("/plan.ics")
async def get_plan_ics(token: str = Query(default="")):
    # Safety: empty ics_token always rejects
    if not settings.ics_token:
        return JSONResponse(
            {"error": {"code": "unauthorized", "message": "ICS feed not configured"}},
            status_code=401,
        )

    # Timing-safe comparison
    if not hmac.compare_digest(token, settings.ics_token):
        return JSONResponse(
            {"error": {"code": "unauthorized", "message": "Invalid token"}},
            status_code=401,
        )

    plan = await plans.get_plan()
    if not plan:
        return JSONResponse(
            {"error": {"code": "plan_not_seeded"}},
            status_code=404,
        )

    week_list = await weeks.list_weeks(plan.id)
    weeks_with_workouts = []
    for week in week_list:
        ws = await workouts.list_by_week(week.id)
        weeks_with_workouts.append((week, ws))

    async with connect() as c:
        row = await (await c.execute(
            "SELECT value FROM settings WHERE key='morning_recap_time'"
        )).fetchone()
    recap_time = row["value"] if row else "07:00"

    cal = build_calendar(
        plan=plan,
        weeks_with_workouts=weeks_with_workouts,
        time_hhmm=recap_time,
        tz=settings.tz,
    )

    return Response(
        content=cal,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": 'inline; filename="plan.ics"',
            "Cache-Control": "private, max-age=60",
        },
    )
