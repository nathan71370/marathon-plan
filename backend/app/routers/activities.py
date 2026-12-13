"""Routes: /api/activities/*."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.garmin import reconcile as reconcile_service
from app.models.activity import Activity
from app.repositories import activities as repo
from app.repositories import workouts as workouts_repo

router = APIRouter(prefix="/api/activities", tags=["activities"])


class MatchBody(BaseModel):
    workout_id: int = Field(gt=0)


@router.get("", response_model=list[Activity])
async def list_activities(
    since: str | None = Query(default=None),
    matched: bool | None = Query(default=None),
) -> list[Activity]:
    """Newest first. Filters compose."""
    since_dt: datetime | None = None
    if since:
        try:
            since_dt = datetime.fromisoformat(since.replace("Z", "+00:00"))
        except ValueError as exc:
            raise HTTPException(400, f"invalid since: {exc}") from exc
    return await repo.list_activities(since=since_dt, matched=matched)


@router.get("/{activity_id}", response_model=Activity)
async def get_activity(activity_id: str) -> Activity:
    a = await repo.get(activity_id)
    if a is None:
        raise HTTPException(404, "activity not found")
    return a


@router.post("/reconcile")
async def reconcile_activities() -> dict[str, int]:
    """Run the automatic matching again on the activities without a session
    (those unlinked by hand are left alone)."""
    return await reconcile_service.reconcile()


@router.post("/{activity_id}/match", response_model=Activity)
async def match_activity(activity_id: str, body: MatchBody) -> Activity:
    """Link to a session by hand. The verdict is recomputed for that session,
    which becomes done (or partial) unless the runner already set a status.
    An activity previously linked to the session is freed."""
    a = await repo.get(activity_id)
    if a is None:
        raise HTTPException(404, "activity not found")
    workout = await workouts_repo.get_by_id(body.workout_id)
    if workout is None:
        raise HTTPException(404, "workout not found")

    await reconcile_service.link_manually(a, workout)

    updated = await repo.get(activity_id)
    if updated is None:
        raise HTTPException(500, "activity disappeared during update")
    return updated


@router.delete("/{activity_id}/match", response_model=Activity)
async def unmatch_activity(activity_id: str) -> Activity:
    """Clear the link by hand: the automatic matching will not link this
    activity again, and the session goes back to planned."""
    a = await repo.get(activity_id)
    if a is None:
        raise HTTPException(404, "activity not found")
    await reconcile_service.unlink(activity_id, source="manual")
    updated = await repo.get(activity_id)
    if updated is None:
        raise HTTPException(500, "activity disappeared during update")
    return updated


@router.get("/{activity_id}/raw")
async def get_raw(activity_id: str) -> Response:
    """Return the cached FIT blob. 404 if the activity is unknown OR has no
    blob stored — distinct log messages for each."""
    exists, blob = await repo.fetch_blob_with_existence(activity_id)
    if not exists:
        raise HTTPException(404, "activity not found")
    if blob is None:
        raise HTTPException(404, "no raw FIT blob stored for this activity")
    return Response(
        content=blob,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="activity-{activity_id}.fit"'
        },
    )
