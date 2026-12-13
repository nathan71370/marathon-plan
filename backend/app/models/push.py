"""Push subscription domain model."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class PushSubscription(BaseModel):
    endpoint: str
    p256dh: str
    auth: str
    user_agent: str | None = None
    created_at: datetime | None = None
    last_sent_at: datetime | None = None
    last_error: str | None = None
