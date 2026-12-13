# backend/app/routers/workouts.py
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from fastapi import APIRouter as _APIRouter
from pydantic import BaseModel

from app.fit_builder import build_fit_file
from app.garmin import reconcile as reconcile_service
from app.garmin import sync as sync_service
from app.garmin.adapter import NotAuthenticatedError
from app.models.domain import Workout
from app.repositories import plans as plans_repo
from app.repositories import workouts as repo

router = APIRouter(prefix="/api/workouts", tags=["workouts"])


class PatchBody(BaseModel):
    status: Literal["planned", "done", "skipped", "partial"] | None = None


class SwapBody(BaseModel):
    target_workout_id: int


@router.get("/{wid}")
async def get_workout(wid: int) -> Workout:
    w = await repo.get_by_id(wid)
    if not w:
        raise HTTPException(404, detail={"error": {"code": "not_found"}})
    return w


@router.patch("/{wid}")
async def patch_workout(wid: int, body: PatchBody) -> Workout:
    if body.status:
        w = await repo.update_status(wid, body.status)
    else:
        w = await repo.get_by_id(wid)
    if not w:
        raise HTTPException(404)
    return w


@router.post("/{wid}/swap")
async def swap(wid: int, body: SwapBody) -> dict:
    try:
        a, b = await repo.swap_dates(wid, body.target_workout_id)
    except ValueError as e:
        raise HTTPException(
            400, detail={"error": {"code": "swap_failed", "message": str(e)}}
        ) from e
    # A moved session may now fit a run that had none.
    await reconcile_service.reconcile()
    return {"a": a, "b": b}


@router.post("/{wid}/reset")
async def reset(wid: int) -> Workout:
    w = await repo.reset_workout(wid)
    if not w:
        raise HTTPException(404)
    return w


@router.get("/{wid}/fit")
async def download_fit(wid: int) -> Response:
    w = await repo.get_by_id(wid)
    if not w:
        raise HTTPException(404, detail={"error": {"code": "not_found"}})
    if w.kind == "rest" or w.structure is None:
        raise HTTPException(400, detail={"error": {"code": "rest_day"}})
    plan = await plans_repo.get_plan()
    if not plan:
        raise HTTPException(500, detail={"error": {"code": "plan_missing"}})
    blob = build_fit_file(plan, w)
    filename = f"S{w.week_id:02d}_{w.kind}_{w.date.isoformat()}.fit"
    return Response(
        content=blob,
        media_type="application/fit",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{wid}/push")
async def push_workout(wid: int) -> dict:
    try:
        garmin_id = await sync_service.push_single(wid)
    except NotAuthenticatedError as e:
        raise HTTPException(
            409, detail={"error": {"code": "not_authenticated"}}
        ) from e
    except ValueError as e:
        msg = str(e)
        if "not found" in msg:
            raise HTTPException(
                404, detail={"error": {"code": "not_found"}}
            ) from e
        raise HTTPException(
            400, detail={"error": {"code": "invalid_workout", "message": msg}}
        ) from e
    except RuntimeError as e:
        # e.g. "No plan seeded" or "week not found" — shouldn't happen on a
        # healthy DB, but surface as structured 500 rather than bare 500.
        raise HTTPException(
            500, detail={"error": {"code": "server_error", "message": str(e)}}
        ) from e
    return {"garmin_workout_id": garmin_id}


plan_actions = _APIRouter(prefix="/api/plan", tags=["plan"])


@plan_actions.post("/reset-all")
async def reset_all() -> dict:
    count = await repo.reset_all()
    return {"reset_count": count}
