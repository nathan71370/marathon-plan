"""GarminAdapter: narrow interface over python-garminconnect.

Keeps Garmin-specific details out of routers/services. Tests inject a mock
adapter; production code resolves the real one via `get_adapter()`.
"""
from __future__ import annotations

import asyncio
import io
import zipfile
from typing import Any, Protocol

import structlog

from app.garmin.state import garmin_state
from app.settings import settings

log = structlog.get_logger()


class NotAuthenticatedError(RuntimeError):
    """Raised when no valid session and no credentials stored."""


class GarminAdapter(Protocol):
    """What sync/push code needs from Garmin. Kept small on purpose."""

    def create_workout(self, payload: dict[str, Any]) -> str: ...
    def schedule_workout(self, garmin_workout_id: str, date_iso: str) -> None: ...
    def delete_workout(self, garmin_workout_id: str) -> None: ...
    def display_name(self) -> str: ...

    # phase 4 — readers
    def list_recent_running(
        self, *, limit: int = 20, start: int = 0
    ) -> list[dict[str, Any]]: ...
    def get_activity_details(self, activity_id: str) -> dict[str, Any]: ...
    def get_activity_splits(self, activity_id: str) -> dict[str, Any]: ...
    def get_activity_hr_in_timezones(self, activity_id: str) -> list[dict[str, Any]]: ...
    def download_activity_fit(self, activity_id: str) -> bytes: ...


class _RealAdapter:
    """Thin wrapper around `garminconnect.Garmin`.

    Constructed only from `get_adapter()`, which also runs the login
    flow (including MFA). Not thread-safe: one caller at a time via
    sync.py's asyncio.Lock.
    """

    def __init__(self, client: Any) -> None:
        self._c = client

    def create_workout(self, payload: dict[str, Any]) -> str:
        # python-garminconnect exposes `upload_workout(workout_json)` which
        # POSTs to /workout-service/workout and returns the created workout
        # dict including `workoutId`.
        res = self._c.upload_workout(payload)
        wid = res.get("workoutId") if isinstance(res, dict) else None
        if not wid:
            raise RuntimeError(f"Garmin upload_workout returned unexpected payload: {res!r}")
        return str(wid)

    def schedule_workout(self, garmin_workout_id: str, date_iso: str) -> None:
        # Signature: schedule_workout(workout_id: int | str, date_str: str).
        # The lib casts workout_id via int() internally; our str of digits is fine.
        self._c.schedule_workout(garmin_workout_id, date_iso)

    def delete_workout(self, garmin_workout_id: str) -> None:
        self._c.delete_workout(garmin_workout_id)

    def display_name(self) -> str:
        return self._c.get_full_name() or self._c.get_user_profile().get(
            "displayName", "Garmin user"
        )

    # phase 4 — readers -------------------------------------------------
    def list_recent_running(
        self, *, limit: int = 20, start: int = 0
    ) -> list[dict[str, Any]]:
        """Running activities, newest first, `limit` of them from offset `start`."""
        items = self._c.get_activities(start, limit, activitytype="running")
        return list(items) if items else []

    def get_activity_details(self, activity_id: str) -> dict[str, Any]:
        # python-garminconnect exposes two distinct endpoints:
        #   • get_activity(id)          → /activity-service/activity/{id}
        #                                 returns summaryDTO + activityTypeDTO + basic splits
        #   • get_activity_details(id)  → /activity-service/activity/{id}/details
        #                                 returns metric time-series (no summaryDTO)
        # Our parser expects the summary endpoint; the name "details" here is
        # kept for historical API stability (it's our own adapter method name,
        # not the Garmin endpoint).
        return self._c.get_activity(activity_id) or {}

    def get_activity_splits(self, activity_id: str) -> dict[str, Any]:
        return self._c.get_activity_splits(activity_id) or {}

    def get_activity_hr_in_timezones(self, activity_id: str) -> list[dict[str, Any]]:
        # Garmin returns a list here despite the lib's `dict` type-hint.
        zones = self._c.get_activity_hr_in_timezones(activity_id)
        return list(zones) if zones else []

    def download_activity_fit(self, activity_id: str) -> bytes:
        """Return raw FIT bytes by unwrapping the ORIGINAL (ZIP) download.

        python-garminconnect's `ActivityDownloadFormat` has no `FIT` value; it
        exposes `ORIGINAL` which returns a ZIP containing the .fit file. We
        extract the first .fit entry and return its bytes so callers can
        store a real FIT blob.
        """
        from garminconnect import Garmin  # type: ignore[import]

        data = self._c.download_activity(
            activity_id, dl_fmt=Garmin.ActivityDownloadFormat.ORIGINAL
        )
        if not data:
            return b""
        raw = bytes(data)
        # Fast path: if the payload is already a raw FIT (starts with header),
        # return it unchanged. FIT files start with a 12- or 14-byte header;
        # bytes 8..12 are the ASCII marker ".FIT".
        if len(raw) >= 12 and raw[8:12] == b".FIT":
            return raw
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                fit_names = [n for n in zf.namelist() if n.lower().endswith(".fit")]
                if not fit_names:
                    return b""
                with zf.open(fit_names[0]) as f:
                    return f.read()
        except zipfile.BadZipFile:
            return b""


def _blocking_mfa_prompt() -> str:
    """Called by python-garminconnect on its worker thread.

    Sets state then blocks on the thread-safe queue — safe because we are
    already running in a worker thread (via asyncio.to_thread in login()).
    """
    garmin_state.set_awaiting_mfa()
    return garmin_state.get_mfa_code_sync()


class MfaRequiredError(RuntimeError):
    """Garmin asks for a code and nobody is there to type it."""


def _no_mfa_prompt() -> str:
    raise MfaRequiredError("mfa_required")


async def login(
    email: str | None = None,
    password: str | None = None,
    *,
    interactive: bool = True,
    use_tokens: bool = True,
) -> GarminAdapter:
    """Perform a fresh login (optionally with passed creds), return adapter.

    `interactive=False` is for the background re-login: if Garmin asks for a
    code the login fails at once instead of waiting for someone to type it.
    `use_tokens=False` skips the tokens on disk (they are the ones that just
    stopped working).
    """
    from garminconnect import Garmin

    token_dir = settings.token_dir
    token_dir.mkdir(parents=True, exist_ok=True)
    garmin_state.set_logging_in()

    # Snapshot inputs for the worker thread (avoid closing over local refs).
    pw_email = email
    pw_password = password

    def _do_login() -> Garmin:
        # 1) Try resume from tokens on disk (no network call if valid)
        if use_tokens:
            try:
                client = Garmin()
                client.login(tokenstore=str(token_dir))
                return client
            except Exception as e:
                log.info("garmin.resume_failed", error=str(e))

        # 2) Fresh login via provided creds
        nonlocal_email, nonlocal_password = pw_email, pw_password
        if nonlocal_email is None or nonlocal_password is None:
            # Can't call the async repo from here (sync thread). Caller must pass creds.
            raise NotAuthenticatedError(
                "No stored credentials — pass email/password to login()"
            )

        client = Garmin(
            email=nonlocal_email,
            password=nonlocal_password,
            prompt_mfa=_blocking_mfa_prompt if interactive else _no_mfa_prompt,
        )
        # Passing tokenstore here makes .login() persist DI OAuth tokens to
        # disk automatically on success — no separate .dump() call needed.
        # (The old garth-based API exposed client.garth.dump(); python-
        # garminconnect's mobile-SSO migration dropped that attribute.)
        client.login(tokenstore=str(token_dir))
        return client

    try:
        client = await asyncio.to_thread(_do_login)
    except NotAuthenticatedError:
        garmin_state.set_error("no_credentials")
        raise
    except Exception as e:
        garmin_state.set_error(str(e)[:200])
        raise

    adapter = _RealAdapter(client)
    garmin_state.set_ok(adapter.display_name())
    _remember(adapter)
    return adapter


async def resume_if_possible() -> GarminAdapter | None:
    """Try to build an adapter from disk tokens; no credentials fallback.

    Used on startup and on /api/health to avoid spurious `error` state when
    the user simply hasn't set up Garmin yet.
    """
    from garminconnect import Garmin

    token_dir = settings.token_dir
    if not token_dir.exists() or not any(token_dir.iterdir()):
        return None
    try:

        def _resume() -> Garmin:
            c = Garmin()
            c.login(tokenstore=str(token_dir))
            return c

        client = await asyncio.to_thread(_resume)
        adapter = _RealAdapter(client)
        garmin_state.set_ok(adapter.display_name())
        _remember(adapter)
        return adapter
    except Exception as e:
        log.info("garmin.resume_failed", error=str(e))
        return None


# --- the live session -------------------------------------------------------
#
# One adapter is kept for the life of the process. Building one means a login
# call to Garmin: doing it on every pull (every 15 minutes) and every push is
# what gets an account rate-limited.

_cached: GarminAdapter | None = None
# The background re-login with saved credentials is tried once per outage, so
# a refused login (changed password, code required) is not hammered.
_relogin_tried = False


def _remember(adapter: GarminAdapter) -> None:
    global _cached, _relogin_tried
    _cached = adapter
    _relogin_tried = False


def forget_adapter() -> None:
    """Drop the live session (logout, or a session Garmin no longer accepts)."""
    global _cached
    _cached = None


async def _relogin_with_saved_credentials() -> GarminAdapter | None:
    global _relogin_tried
    if _relogin_tried:
        return None
    _relogin_tried = True
    from app.repositories import credentials as creds_repo

    try:
        creds = await creds_repo.load()
    except Exception as e:  # unreadable row (encryption key changed)
        log.warning("garmin.credentials_unreadable", error=str(e))
        return None
    if creds is None:
        return None
    try:
        adapter = await login(creds[0], creds[1], interactive=False, use_tokens=False)
    except Exception as e:
        log.warning("garmin.relogin_failed", error=str(e)[:200])
        return None
    log.info("garmin.relogin_ok")
    return adapter


# --- DI seam for tests -----------------------------------------------------

_override: GarminAdapter | None = None


def set_adapter_for_tests(adapter: GarminAdapter | None) -> None:
    """Called by the `mock_garmin` fixture to inject a mock."""
    global _override, _relogin_tried
    _override = adapter
    _relogin_tried = False
    forget_adapter()


async def get_adapter(*, refresh: bool = False, relogin: bool = False) -> GarminAdapter:
    """The live Garmin session.

    `refresh=True` drops the session in memory and rebuilds it: from the
    tokens on disk, then (once per outage) from the saved credentials.
    `relogin=True` goes straight to the saved credentials: for when the
    tokens on disk load but Garmin no longer accepts them.
    """
    if _override is not None:
        return _override
    if refresh or relogin:
        forget_adapter()
    if _cached is not None:
        return _cached
    adapter = None if relogin else await resume_if_possible()
    if adapter is None:
        adapter = await _relogin_with_saved_credentials()
    if adapter is None:
        # Expired tokens / revoked session. Flip the state back to idle so
        # /api/health correctly reports `unauthenticated` rather than
        # silently staying `ok` (an explicit login error is kept).
        if garmin_state.state != "error":
            garmin_state.set_idle()
        raise NotAuthenticatedError("Garmin session not available")
    return adapter
