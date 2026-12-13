"""Routes: /api/garmin/*. Sync, unsync, status, SSE streaming."""
from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.db import connect
from app.garmin import sync as sync_service
from app.garmin.adapter import NotAuthenticatedError
from app.garmin.workout_builder import content_hash
from app.models.domain import Workout
from app.repositories import pushes as pushes_repo
from app.repositories.workouts import row_to_workout
from app.scheduler import get_scheduler

router = APIRouter(prefix="/api/garmin", tags=["garmin"])

# Active sync jobs: job_id → asyncio.Queue of events. Single-user app, but
# keyed by id for future-proofing.
_jobs: dict[str, asyncio.Queue[dict]] = {}


class SyncPlanBody(BaseModel):
    # Placeholder: reserved for future "preview the diff without applying"
    # behaviour. Currently accepted and ignored by run_sync.
    dry_run: bool = False


async def _pushable_workouts() -> list[Workout]:
    """Workouts that are eligible for Garmin sync (kind != rest + structured).

    The race-day row (kind='race', structure_json=NULL) is excluded so that
    sync-status doesn't perpetually report it as "out of sync" — see also
    the same filter in garmin.sync._load_context.
    """
    async with connect() as c:
        rows = await (await c.execute(
            "SELECT * FROM workouts "
            "WHERE kind != 'rest' AND structure_json IS NOT NULL"
        )).fetchall()
    return [row_to_workout(r) for r in rows]


@router.get("/sync-status")
async def sync_status() -> dict:
    workouts = await _pushable_workouts()
    pushes = await pushes_repo.list_all()
    pushes_by_id = {p.workout_id: p for p in pushes}

    in_sync = 0
    out_of_sync = 0
    for w in workouts:
        p = pushes_by_id.get(w.id)
        if (
            p
            and p.content_hash == content_hash(w)
            and p.scheduled_date == w.date.isoformat()
        ):
            in_sync += 1
        else:
            out_of_sync += 1

    last_sync_at = max((p.pushed_at for p in pushes), default=None)
    return {
        "in_sync": in_sync,
        "out_of_sync": out_of_sync,
        "last_sync_at": last_sync_at,
    }


@router.post("/sync-plan", status_code=202)
async def start_sync_plan(body: SyncPlanBody) -> dict:
    job_id = uuid.uuid4().hex
    queue: asyncio.Queue[dict] = asyncio.Queue()
    _jobs[job_id] = queue

    async def _on_event(ev: dict) -> None:
        await queue.put(ev)

    async def _run() -> None:
        try:
            # sleep_between=0: no artificial delay between Garmin API calls.
            # The Garmin adapter handles its own rate limiting internally;
            # the 0.6 s default in sync.py was a courtesy sleep that added
            # latency without benefit in practice (and broke test timing).
            await sync_service.run_sync(on_event=_on_event, sleep_between=0)
        except NotAuthenticatedError:
            await queue.put({"type": "error", "code": "not_authenticated"})
        except sync_service.SyncInProgressError:
            await queue.put({"type": "error", "code": "sync_in_progress"})
        except Exception as e:
            await queue.put({
                "type": "error", "code": "unknown", "message": str(e)[:200],
            })
        finally:
            await queue.put({"type": "_end"})

    asyncio.create_task(_run())
    return {"job_id": job_id}


@router.get("/sync-plan/stream")
async def stream_sync_plan(job_id: str = Query(...)) -> StreamingResponse:
    queue = _jobs.get(job_id)
    if queue is None:
        raise HTTPException(404, detail={"error": {"code": "unknown_job"}})

    async def _gen() -> AsyncIterator[str]:
        try:
            while True:
                ev = await queue.get()
                if ev.get("type") == "_end":
                    return
                yield f"data: {json.dumps(ev)}\n\n"
        finally:
            _jobs.pop(job_id, None)

    return StreamingResponse(_gen(), media_type="text/event-stream")


@router.post("/unsync-plan")
async def unsync_plan() -> dict:
    try:
        count = await sync_service.unsync_all()
    except NotAuthenticatedError as e:
        raise HTTPException(
            409, detail={"error": {"code": "not_authenticated"}}
        ) from e
    return {"deleted_count": count}


@router.post("/pull-activities")
async def manual_pull() -> dict[str, int]:
    """Manual trigger for the Phase 4 pull (§4.4). Returns the subset of
    counters users care about. `skipped` is surfaced only in logs."""
    summary = await get_scheduler().tick_now()
    return {
        "fetched": summary.get("fetched", 0),
        "matched": summary.get("matched", 0),
    }
