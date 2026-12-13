"""In-memory Garmin auth state + MFA code queue.

Holds the live state-machine for the login flow:
  idle → logging_in → awaiting_mfa (optional) → ok | error

MFA bridge uses a threading.Queue (maxsize=1) instead of an asyncio.Queue.
This is intentional: python-garminconnect calls the MFA prompt from a worker
thread (via asyncio.to_thread), so we need a thread-safe primitive.  Async
callers drain it with ``await asyncio.to_thread(...)``.
"""
from __future__ import annotations

import asyncio
import contextlib
import queue as std_queue
from dataclasses import dataclass, field
from typing import Literal

AuthState = Literal["idle", "logging_in", "awaiting_mfa", "ok", "error"]


@dataclass
class GarminState:
    state: AuthState = "idle"
    garmin_display_name: str | None = None
    error: str | None = None
    _mfa_queue: std_queue.Queue[str] = field(
        default_factory=lambda: std_queue.Queue(maxsize=1)
    )

    def set_idle(self) -> None:
        self.state = "idle"
        self.garmin_display_name = None
        self.error = None

    def set_logging_in(self) -> None:
        self.state = "logging_in"
        self.error = None

    def set_awaiting_mfa(self) -> None:
        self.state = "awaiting_mfa"

    def set_ok(self, display_name: str) -> None:
        self.state = "ok"
        self.garmin_display_name = display_name
        self.error = None

    def set_error(self, message: str) -> None:
        self.state = "error"
        self.error = message

    async def get_mfa_code(self, timeout: float = 180.0) -> str:
        """Async-friendly blocking get; offloads the blocking call to a thread."""
        return await asyncio.to_thread(self._mfa_queue.get, True, timeout)

    def submit_mfa_code(self, code: str) -> None:
        """Non-blocking; overwrites any stale code. Silently drops if queue is
        full due to a concurrent submit — the first one wins."""
        try:
            while True:
                self._mfa_queue.get_nowait()
        except std_queue.Empty:
            pass
        with contextlib.suppress(std_queue.Full):
            self._mfa_queue.put_nowait(code)

    def get_mfa_code_sync(self, timeout: float = 180.0) -> str:
        """Synchronous blocking get, for callers running in worker threads
        (e.g. python-garminconnect's blocking prompt_mfa callback)."""
        return self._mfa_queue.get(True, timeout)


# Module-level singleton
garmin_state = GarminState()
