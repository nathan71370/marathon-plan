# backend/app/routers/admin.py
import asyncio
import hmac
import shutil

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from app.auth import COOKIE_NAME
from app.garmin import adapter as garmin_adapter
from app.garmin import fit_reader
from app.garmin.state import garmin_state
from app.repositories import activities as acts_repo
from app.repositories import credentials as creds_repo
from app.repositories.plans import get_physiology
from app.services import zones as zones_service
from app.settings import settings

router = APIRouter(prefix="/api/admin", tags=["admin"])

class LoginBody(BaseModel):
    token: str

@router.post("/login")
async def login(body: LoginBody, response: Response) -> dict:
    if not settings.auth_enabled:
        # no token configured: sign-in is off, anything is accepted
        return {"ok": True, "mode": "dev"}
    if not hmac.compare_digest(body.token, settings.auth_token):
        raise HTTPException(status_code=401, detail={"error": {"code": "invalid_token"}})
    response.set_cookie(
        key=COOKIE_NAME,
        value=body.token,
        max_age=31_536_000,   # 1 an
        httponly=True,
        secure=True,
        samesite="strict",
    )
    return {"ok": True}


# ---------------------------------------------------------------------------
# Garmin credentials + auth-state + MFA
# ---------------------------------------------------------------------------


class GarminCredentialsBody(BaseModel):
    email: str
    password: str


class MfaBody(BaseModel):
    code: str = Field(pattern=r"^\d{4,8}$")


async def _run_login_and_store(email: str, password: str) -> None:
    try:
        await garmin_adapter.login(email=email, password=password)
        # Success → persist creds encrypted so future resumes can re-login
        # automatically when DI tokens expire.
        await creds_repo.save(email, password)
    except Exception:
        # error state already set in adapter.login
        pass


@router.post("/garmin-credentials", status_code=202)
async def post_garmin_credentials(body: GarminCredentialsBody) -> dict:
    """Kick off login as a background task; return current state.

    The client then polls /garmin-auth-state until ok/error.
    Uses asyncio.create_task so the coroutine starts immediately on the same
    event loop, giving it a chance to transition state before we return.
    """
    garmin_state.set_logging_in()
    asyncio.create_task(_run_login_and_store(body.email, body.password))
    # Yield to the new task so it can transition to awaiting_mfa or ok
    await asyncio.sleep(0.05)
    return {"state": garmin_state.state}


@router.get("/garmin-auth-state")
async def get_garmin_auth_state() -> dict:
    body: dict = {"state": garmin_state.state}
    if garmin_state.garmin_display_name:
        body["garmin_display_name"] = garmin_state.garmin_display_name
    if garmin_state.error:
        body["error"] = garmin_state.error
    return body


@router.post("/mfa")
async def post_mfa(body: MfaBody) -> dict:
    garmin_state.submit_mfa_code(body.code)
    return {"ok": True}


@router.delete("/garmin-credentials")
async def delete_garmin_credentials() -> dict:
    await creds_repo.clear()
    token_dir = garmin_adapter.settings.token_dir
    if token_dir.exists():
        for p in token_dir.iterdir():
            if p.is_file():
                p.unlink()
            elif p.is_dir():
                shutil.rmtree(p)
    garmin_adapter.forget_adapter()
    garmin_state.set_idle()
    return {"ok": True}


@router.post("/rebucket-zones")
async def rebucket_zones() -> dict:
    """Re-run FIT → bucket → hr_zones_plan_json on every stored activity with a blob.

    Idempotent. Used after a zone-bounds change or as a one-shot migration.
    """
    phys = await get_physiology()
    zones = (phys or {}).get("zones") or {}
    rows = await acts_repo.iter_activities_with_blob()

    processed = 0
    updated = 0
    skipped = 0
    failed = 0
    for aid, blob in rows:
        processed += 1
        if not blob:
            skipped += 1
            continue
        samples = fit_reader.extract_hr_samples(bytes(blob))
        if not samples:
            failed += 1
            continue
        bucket = zones_service.bucket_hr_samples(samples, zones)
        await acts_repo.update_hr_zones_plan(aid, bucket)
        updated += 1

    return {
        "processed": processed,
        "updated": updated,
        "skipped_no_blob": skipped,
        "failed_parse": failed,
    }
