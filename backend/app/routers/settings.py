from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from app.db import connect
from app.repositories import plans as plans_repo
from app.settings import settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("/calendar-url")
async def calendar_url(request: Request) -> dict:
    host = request.headers.get("host", "localhost")
    token = settings.ics_token
    async with connect() as c:
        row = await (await c.execute(
            "SELECT value FROM settings WHERE key='morning_recap_time'"
        )).fetchone()
    recap_time = row["value"] if row else "07:00"
    return {
        "webcal_url": f"webcal://{host}/api/ics/plan.ics?token={token}",
        "https_url": f"https://{host}/api/ics/plan.ics?token={token}",
        "morning_recap_time": recap_time,
    }


class MorningRecapBody(BaseModel):
    enabled: bool
    time_hhmm: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    days: list[int] = Field(min_length=0, max_length=7)


@router.get("/morning-recap")
async def get_morning_recap() -> dict:
    async with connect() as c:
        rows = await (await c.execute(
            "SELECT key, value FROM settings WHERE key IN "
            "('morning_recap_enabled','morning_recap_time','morning_recap_days')"
        )).fetchall()
    by_key = {r["key"]: r["value"] for r in rows}
    raw_days = by_key.get("morning_recap_days", "1,2,3,4,5,6,7")
    try:
        days = sorted({int(x) for x in raw_days.split(",") if x.strip()})
    except ValueError:
        days = []
    return {
        "enabled": by_key.get("morning_recap_enabled", "true") == "true",
        "time_hhmm": by_key.get("morning_recap_time", "07:00"),
        "days": days,
    }


@router.put("/morning-recap")
async def put_morning_recap(body: MorningRecapBody) -> dict:
    for d in body.days:
        if d < 1 or d > 7:
            raise HTTPException(400, "days must be 1..7")
    days_csv = ",".join(str(d) for d in sorted(set(body.days)))
    async with connect() as c:
        for key, value in (
            ("morning_recap_enabled", "true" if body.enabled else "false"),
            ("morning_recap_time", body.time_hhmm),
            ("morning_recap_days", days_csv),
        ):
            await c.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
        await c.commit()

    from app.scheduler import get_scheduler
    scheduler = get_scheduler()
    if body.enabled:
        await scheduler.schedule_morning_recap(body.time_hhmm)
    else:
        await scheduler.unschedule_morning_recap()

    return {"ok": True}


class ZoneBounds(BaseModel):
    bpm: list[int] = Field(min_length=2, max_length=2)


class PhysiologyBody(BaseModel):
    fc_max: int = Field(ge=120, le=230)
    vma_kmh: float = Field(ge=5.0, le=30.0)
    zones: dict[str, ZoneBounds]

    @field_validator("zones")
    @classmethod
    def _contiguous_five_zones(cls, v: dict[str, ZoneBounds]) -> dict[str, ZoneBounds]:
        keys = ["z1", "z2", "z3", "z4", "z5"]
        missing = [k for k in keys if k not in v]
        if missing:
            raise ValueError(f"missing zones: {missing}")
        for i in range(4):
            hi = v[keys[i]].bpm[1]
            lo = v[keys[i + 1]].bpm[0]
            if hi != lo:
                raise ValueError(
                    f"zones not contiguous: {keys[i]}.high={hi} vs {keys[i+1]}.low={lo}"
                )
        for k, z in v.items():
            if z.bpm[0] > z.bpm[1]:
                raise ValueError(f"{k}: low > high")
        return v


@router.get("/physiology")
async def get_physiology() -> dict:
    phys = await plans_repo.get_physiology()
    if not phys:
        raise HTTPException(404, "no plan")
    return phys


@router.put("/physiology")
async def put_physiology(body: PhysiologyBody) -> dict:
    for k, z in body.zones.items():
        if z.bpm[1] > body.fc_max:
            raise HTTPException(
                422, f"{k}.high ({z.bpm[1]}) > fc_max ({body.fc_max})"
            )
    zones_dict = {k: {"bpm": z.bpm} for k, z in body.zones.items()}
    await plans_repo.update_physiology(body.fc_max, body.vma_kmh, zones_dict)
    return {"ok": True}
