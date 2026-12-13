"""Routes: the account's AI key (/api/settings/ai) and the recalculation of
the plan by the AI coach (/api/plan/recalculate, /api/plan/proposal)."""
from __future__ import annotations

import asyncio
import re
from typing import Literal
from urllib.parse import urlsplit

import structlog
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.ai import replan
from app.ai.provider import DEFAULTS, AiCall, AiFailure, ask, provider_of_key
from app.garmin import reconcile as reconcile_service
from app.repositories import ai_settings as ai_repo
from app.repositories import proposals as proposals_repo

log = structlog.get_logger()
router = APIRouter(tags=["ai"])

# A key is printable ASCII without spaces (anything that can go in a header).
_KEY = re.compile(r"^[\x21-\x7e]{20,300}$")
_MODEL = re.compile(r"^[\x21-\x7e]{1,100}$")
# Kept referenced so a running recalculation is not garbage-collected.
_tasks: set[asyncio.Task] = set()


def _fail(status: int, code: str, message: str | None = None) -> HTTPException:
    error = {"code": code}
    if message:
        error["message"] = message
    return HTTPException(status, detail={"error": error})


def _ai_error(e: AiFailure) -> HTTPException:
    return _fail(502, e.code)


class AiSettingsBody(BaseModel):
    api_key: str | None = None
    model: str | None = None
    base_url: str | None = None


def _clean_base_url(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    value = value.strip()
    parts = urlsplit(value)
    if (
        len(value) > 300 or parts.scheme != "https" or not parts.hostname
        or parts.username or parts.password or parts.query or parts.fragment
    ):
        raise _fail(422, "bad_base_url", "The service address must be a full https:// address.")
    return f"https://{parts.netloc}{parts.path}".rstrip("/")


def _clean_model(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    value = value.strip()
    if not _MODEL.match(value):
        raise _fail(422, "bad_model_name", "A model name is 100 characters at most, no spaces.")
    return value


async def _settings_view() -> dict:
    current = await ai_repo.get()
    return {
        "configured": current is not None,
        "provider": current.provider if current else None,
        "key_hint": current.key_last4 if current else None,
        "model": current.model if current else None,
        "base_url": current.base_url if current else None,
        "defaults": DEFAULTS,
    }


@router.get("/api/settings/ai")
async def get_ai_settings() -> dict:
    return await _settings_view()


@router.put("/api/settings/ai")
async def put_ai_settings(body: AiSettingsBody) -> dict:
    base_url = _clean_base_url(body.base_url)
    model = _clean_model(body.model)
    api_key = body.api_key.strip() if body.api_key else None
    if api_key is not None:
        if not _KEY.match(api_key):
            raise _fail(422, "bad_key_format", "This does not look like an API key.")
        try:
            await ai_repo.save_key(api_key, provider_of_key(api_key))
        except RuntimeError as e:  # no encryption key on the server
            raise _fail(500, "encryption_not_configured") from e
    elif await ai_repo.get() is None:
        raise _fail(422, "no_key", "Paste the key of your AI service.")
    await ai_repo.save_options(base_url, model)
    return await _settings_view()


@router.delete("/api/settings/ai")
async def delete_ai_settings() -> dict:
    await ai_repo.clear()
    return {"ok": True}


async def _call_base() -> dict:
    """The saved key and options, as keyword arguments of an AiCall."""
    current = await ai_repo.get()
    if current is None:
        raise _fail(409, "no_key")
    try:
        api_key = await ai_repo.load_key()
    except ai_repo.UnreadableKeyError as e:
        raise _fail(409, "unreadable_key") from e
    if api_key is None:
        raise _fail(409, "no_key")
    return {"api_key": api_key, "base_url": current.base_url, "model": current.model}


@router.post("/api/settings/ai/test")
async def test_ai_settings() -> dict:
    """One tiny request to check the key, the address and the model."""
    base = await _call_base()
    call = AiCall(
        **base,
        system="You check that a connection works.",
        user='Answer with the JSON object {"ok": true}.',
        schema={
            "type": "object",
            "properties": {"ok": {"type": "boolean"}},
            "required": ["ok"],
            "additionalProperties": False,
        },
        effort="low",
        max_tokens=2000,
    )
    try:
        await ask(call)
    except AiFailure as e:
        raise _ai_error(e) from None
    return {"ok": True}


class RecalculateBody(BaseModel):
    note: str | None = Field(default=None, max_length=1000)
    lang: Literal["fr", "en"] = "fr"


async def _run_recalculation(proposal_id: int, call: AiCall, changeable: dict) -> None:
    try:
        answer = await ask(call)
        summary, changes = replan.clean_answer(answer, changeable)
    except AiFailure as e:
        log.warning("replan.failed", proposal_id=proposal_id, code=e.code)
        await proposals_repo.set_failed(proposal_id, e.code)
        return
    except ValueError:
        log.warning("replan.failed", proposal_id=proposal_id, code="invalid_answer")
        await proposals_repo.set_failed(proposal_id, "invalid_answer")
        return
    except Exception as e:  # never leave a proposal running forever
        log.error("replan.crashed", proposal_id=proposal_id, error=str(e)[:200])
        await proposals_repo.set_failed(proposal_id, "unreachable")
        return
    await proposals_repo.set_ready(proposal_id, summary, changes)
    log.info("replan.ready", proposal_id=proposal_id, changes=len(changes))


@router.post("/api/plan/recalculate", status_code=202)
async def recalculate(body: RecalculateBody) -> dict:
    """Ask the AI coach to adjust the sessions to come. Answers at once with a
    running proposal; poll GET /api/plan/proposal for the result."""
    base = await _call_base()
    if await proposals_repo.has_running():
        raise _fail(409, "already_running")
    context = await replan.load_context()
    if context is None or not context["changeable"]:
        raise _fail(409, "nothing_to_recalculate")
    note = body.note.strip() if body.note and body.note.strip() else None
    system, user = replan.build_prompt(context["document"], note, body.lang)
    call = AiCall(**base, system=system, user=user, schema=replan.ANSWER_SCHEMA)

    # A proposal waiting for review is replaced by the new one.
    previous = await proposals_repo.latest()
    if previous and previous["status"] in ("ready", "failed"):
        await proposals_repo.set_status(previous["id"], "discarded")
    provider = provider_of_key(base["api_key"])
    proposal = await proposals_repo.create_running(
        note, body.lang, base["model"] or DEFAULTS[provider]["model"]
    )
    task = asyncio.create_task(
        _run_recalculation(proposal["id"], call, context["changeable"])
    )
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return proposal


@router.get("/api/plan/proposal")
async def get_proposal() -> dict | None:
    return await proposals_repo.latest()


class ApplyBody(BaseModel):
    workout_ids: list[int] | None = None


@router.post("/api/plan/proposal/{proposal_id}/apply")
async def apply_proposal(proposal_id: int, body: ApplyBody | None = None) -> dict:
    proposal = await proposals_repo.get(proposal_id)
    if proposal is None:
        raise HTTPException(404, detail={"error": {"code": "not_found"}})
    if proposal["status"] != "ready":
        raise _fail(409, "not_ready")
    changes = proposal["changes"]
    if body is not None and body.workout_ids is not None:
        wanted = set(body.workout_ids)
        changes = [ch for ch in changes if ch["workout_id"] in wanted]
    try:
        await replan.apply(proposal_id, changes)
    except replan.StaleProposalError as e:
        raise _fail(409, "stale") from e
    # A day that became a session may fit a run that had none.
    await reconcile_service.reconcile()
    result = await proposals_repo.get(proposal_id)
    assert result is not None
    return result


@router.post("/api/plan/proposal/{proposal_id}/revert")
async def revert_proposal(proposal_id: int) -> dict:
    proposal = await proposals_repo.get(proposal_id)
    if proposal is None:
        raise HTTPException(404, detail={"error": {"code": "not_found"}})
    latest = await proposals_repo.latest()
    if proposal["status"] != "applied" or latest is None or latest["id"] != proposal_id:
        raise _fail(409, "not_ready")
    snapshot = await proposals_repo.applied_snapshot(proposal_id)
    await replan.revert(proposal_id, snapshot)
    for item in snapshot:
        await reconcile_service.refresh_verdict(item["workout_id"])
    result = await proposals_repo.get(proposal_id)
    assert result is not None
    return result


@router.delete("/api/plan/proposal/{proposal_id}")
async def discard_proposal(proposal_id: int) -> dict:
    proposal = await proposals_repo.get(proposal_id)
    if proposal is None:
        raise HTTPException(404, detail={"error": {"code": "not_found"}})
    if proposal["status"] not in ("ready", "failed"):
        raise _fail(409, "not_ready")
    await proposals_repo.set_status(proposal_id, "discarded")
    return {"ok": True}
