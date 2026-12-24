# backend/app/routers/plan.py
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.engine.generator import PlanError, PlanRequest, generate
from app.services import plan_creation, tuneup
from fastapi.responses import JSONResponse
from app.settings import settings
from app.models.api import FullPlanResponse, TodayResponse, WeekWithWorkouts
from app.repositories import plans, weeks, workouts

router = APIRouter(prefix="/api/plan", tags=["plan"])

def today_local() -> date:
    return datetime.now(ZoneInfo(settings.tz)).date()

class RaceResult(BaseModel):
    distance_km: float = Field(gt=0.5, le=100)
    time_s: int = Field(gt=120, le=86400)


class PlanRequestBody(BaseModel):
    race_name: str = Field(min_length=1, max_length=80)
    race_date: date
    distance_km: float = Field(ge=3, le=100)
    goal_time_s: int | None = Field(default=None, gt=300, le=86400)
    vma_kmh: float | None = Field(default=None, ge=8, le=26)
    pr: RaceResult | None = None
    hr_max: int = Field(ge=120, le=230)
    weekly_km: float = Field(ge=0, le=200)
    run_days: list[int] = Field(min_length=1, max_length=7)
    long_run_day: int = Field(ge=1, le=7)
    lang: Literal["fr", "en"] = "fr"


class CreatePlanBody(PlanRequestBody):
    replace: bool = False


def _draft(body: PlanRequestBody) -> dict:
    request = PlanRequest(
        race_name=body.race_name.strip(),
        race_date=body.race_date,
        distance_km=body.distance_km,
        goal_time_s=body.goal_time_s,
        vma_kmh=body.vma_kmh,
        pr_distance_km=body.pr.distance_km if body.pr else None,
        pr_time_s=body.pr.time_s if body.pr else None,
        hr_max=body.hr_max,
        weekly_km=body.weekly_km,
        run_days=tuple(body.run_days),
        long_run_day=body.long_run_day,
        lang=body.lang,
    )
    try:
        return generate(request, today_local())
    except PlanError as e:
        raise HTTPException(422, detail={"error": {"code": e.code, **e.extra}}) from e


@router.get("/defaults")
async def plan_defaults() -> dict:
    """What the creation form starts from."""
    return await plan_creation.defaults(today_local())


@router.post("/preview")
async def preview_plan(body: PlanRequestBody) -> dict:
    """The plan this request would give. Nothing is saved."""
    return _draft(body)


@router.post("", status_code=201)
async def create_plan(body: CreatePlanBody) -> dict:
    result = await plan_creation.save(_draft(body), replace=body.replace)
    if result is None:
        raise HTTPException(409, detail={"error": {"code": "plan_exists"}})
    return result


class TuneUpBody(BaseModel):
    date: date
    distance_km: float = Field(ge=3, le=50)
    lang: Literal["fr", "en"] = "fr"


class TuneUpResultBody(BaseModel):
    time_s: int | None = Field(default=None, gt=300, le=36000)


def _tuneup_error(e: tuneup.TuneUpError) -> HTTPException:
    return HTTPException(e.status, detail={"error": {"code": e.code}})


@router.get("/tune-ups")
async def list_tune_ups() -> list[dict]:
    """The shorter races run during the plan, with their results."""
    return await tuneup.list_all()


@router.post("/tune-ups", status_code=201)
async def add_tune_up(body: TuneUpBody) -> dict:
    """Turn a day into a race and lighten the days around it."""
    try:
        return await tuneup.add(body.date, body.distance_km, body.lang, today_local())
    except tuneup.TuneUpError as e:
        raise _tuneup_error(e) from e


@router.put("/tune-ups/{tuneup_id}/result")
async def set_tune_up_result(tuneup_id: int, body: TuneUpResultBody) -> dict:
    """The time run, typed by hand; `null` clears it."""
    try:
        await tuneup.set_result(tuneup_id, body.time_s, today_local())
    except tuneup.TuneUpError as e:
        raise _tuneup_error(e) from e
    return {"ok": True}


@router.delete("/tune-ups/{tuneup_id}")
async def remove_tune_up(tuneup_id: int) -> dict:
    """Take the race out: the week goes back to what it was."""
    try:
        await tuneup.remove(tuneup_id)
    except tuneup.TuneUpError as e:
        raise _tuneup_error(e) from e
    return {"ok": True}


@router.get("")
async def get_full_plan() -> FullPlanResponse:
    plan = await plans.get_plan()
    if not plan:
        raise HTTPException(404, detail={"error": {"code": "plan_not_seeded"}})
    week_list = await weeks.list_weeks(plan.id)
    weeks_with = []
    total_km_planned = 0.0
    total_km_done = 0.0
    for w in week_list:
        ws = await workouts.list_by_week(w.id)
        total_km_planned += w.planned_km
        total_km_done += sum((x.distance_km or 0) for x in ws if x.status == "done")
        weeks_with.append(WeekWithWorkouts(**w.model_dump(), workouts=ws))
    days_to_race = (plan.race_date - today_local()).days
    return FullPlanResponse(
        plan=plan,
        weeks=weeks_with,
        stats={
            "total_km_planned": total_km_planned,
            "total_km_done": total_km_done,
            "days_to_race": days_to_race,
        },
    )

@router.get("/today")
async def get_today() -> TodayResponse:
    plan = await plans.get_plan()
    if not plan:
        raise HTTPException(404, detail={"error": {"code": "plan_not_seeded"}})
    today = today_local()
    week = await weeks.get_week_containing_date(plan.id, today)
    if not week:
        raise HTTPException(404, detail={"error": {"code": "no_week_for_today"}})
    workout = await workouts.get_by_date(today)
    next_w = await workouts.get_next_after(today)
    week_workouts = await workouts.list_by_week(week.id)
    km_done = sum((x.distance_km or 0) for x in week_workouts if x.status == "done")
    return TodayResponse(
        today=workout,
        week=week,
        next_workout=next_w,
        km_this_week=km_done,
        km_planned_this_week=week.planned_km,
        days_to_race=(plan.race_date - today).days,
    )

@router.get("/export.json")
async def export_plan() -> JSONResponse:
    plan = await plans.get_plan()
    if not plan:
        raise HTTPException(404, detail={"error": {"code": "plan_not_seeded"}})
    week_list = await weeks.list_weeks(plan.id)
    nested = []
    for w in week_list:
        ws = await workouts.list_by_week(w.id)
        nested.append({
            **w.model_dump(mode="json"),
            "workouts": [wo.model_dump(mode="json") for wo in ws],
        })
    payload = {
        "version": "1",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "plan": plan.model_dump(mode="json"),
        "weeks": nested,
    }
    filename = f"marathon-plan-{datetime.now().strftime('%Y-%m-%d')}.json"
    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
