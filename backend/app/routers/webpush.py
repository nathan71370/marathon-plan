"""Routes: /api/webpush/*."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.models.push import PushSubscription
from app.repositories import push_subscriptions as repo
from app.webpush import sender
from app.webpush.vapid import get_public_key

router = APIRouter(prefix="/api/webpush", tags=["webpush"])


class SubscribeKeys(BaseModel):
    p256dh: str
    auth: str


class SubscribeBody(BaseModel):
    endpoint: str
    keys: SubscribeKeys
    userAgent: str | None = None


class UnsubscribeBody(BaseModel):
    endpoint: str


@router.get("/vapid-public")
async def vapid_public() -> dict:
    key = await get_public_key()
    if key is None:
        raise HTTPException(503, "vapid keys not initialised")
    return {"key": key}


@router.post("/subscribe")
async def subscribe(body: SubscribeBody) -> dict:
    await repo.upsert(PushSubscription(
        endpoint=body.endpoint,
        p256dh=body.keys.p256dh,
        auth=body.keys.auth,
        user_agent=body.userAgent,
    ))
    return {"ok": True}


@router.delete("/subscribe")
async def unsubscribe(body: UnsubscribeBody) -> dict:
    await repo.delete_by_endpoint(body.endpoint)
    return {"ok": True}


@router.post("/test")
async def test_notification() -> dict:
    count = await repo.count()
    result = await sender.send_to_all({
        "title": "Test notification",
        "body": "Si tu vois ça, le push marche.",
        "icon": "/icons/icon-192.png",
        "tag": "test-notif",
    })
    return {
        "sent": result["sent"],
        "removed": result["removed"],
        "subscription_count": count,
    }
