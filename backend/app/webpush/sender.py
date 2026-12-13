"""Thin wrapper around pywebpush.webpush with batch send + dead-endpoint cleanup."""
from __future__ import annotations

import asyncio
import json
from typing import TypedDict

import structlog
from pywebpush import WebPushException, webpush

from app.repositories import push_subscriptions as repo
from app.settings import settings
from app.webpush.vapid import get_private_key_b64url

log = structlog.get_logger()



class SendResult(TypedDict):
    sent: int
    removed: int


class Payload(TypedDict, total=False):
    title: str
    body: str
    icon: str
    tag: str
    data: dict


def _send_one_sync(
    endpoint: str, p256dh: str, auth: str, payload: dict, priv_b64url: str
) -> None:
    webpush(
        subscription_info={
            "endpoint": endpoint,
            "keys": {"p256dh": p256dh, "auth": auth},
        },
        data=json.dumps(payload),
        vapid_private_key=priv_b64url,
        vapid_claims={"sub": settings.vapid_subject},
    )


async def send_to_all(payload: Payload) -> SendResult:
    """Send the payload to every registered subscription.

    On 404/410 the push service tells us the subscription is dead — we delete
    it and count it as removed. Other errors are logged per-subscription and
    counted only as "not sent" (we don't remove the row in case it's
    transient).
    """
    subs = await repo.list_all()
    if not subs:
        return SendResult(sent=0, removed=0)

    priv_b64url = await get_private_key_b64url()
    sent = 0
    removed = 0
    for sub in subs:
        try:
            await asyncio.to_thread(
                _send_one_sync,
                sub.endpoint, sub.p256dh, sub.auth, dict(payload), priv_b64url,
            )
            await repo.record_success(sub.endpoint)
            sent += 1
        except WebPushException as e:
            status = getattr(e.response, "status_code", None)
            if status in (404, 410):
                await repo.delete_by_endpoint(sub.endpoint)
                removed += 1
                log.info("webpush.endpoint_gone", endpoint=sub.endpoint, status=status)
            else:
                await repo.record_error(sub.endpoint, str(e)[:200])
                log.warning("webpush.send_failed", endpoint=sub.endpoint, error=str(e))
        except Exception as e:
            await repo.record_error(sub.endpoint, str(e)[:200])
            log.warning("webpush.send_unexpected", endpoint=sub.endpoint, error=str(e))

    return SendResult(sent=sent, removed=removed)
