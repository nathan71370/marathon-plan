import pytest

from app.garmin import adapter as garmin_adapter
from app.garmin.state import garmin_state


@pytest.fixture(autouse=True)
def _reset_state():
    garmin_state.set_idle()
    garmin_adapter.set_adapter_for_tests(None)
    yield
    garmin_state.set_idle()
    garmin_adapter.set_adapter_for_tests(None)


@pytest.mark.asyncio
async def test_get_adapter_raises_when_not_authenticated(tmp_path, monkeypatch):
    monkeypatch.setattr(garmin_adapter.settings, "token_dir", tmp_path / "never")
    with pytest.raises(garmin_adapter.NotAuthenticatedError):
        await garmin_adapter.get_adapter()


@pytest.mark.asyncio
async def test_get_adapter_returns_override_when_set():
    class Stub:
        def create_workout(self, p): return "gw-99"
        def schedule_workout(self, wid, d): pass
        def delete_workout(self, wid): pass
        def display_name(self): return "Stub"

    stub = Stub()
    garmin_adapter.set_adapter_for_tests(stub)
    got = await garmin_adapter.get_adapter()
    assert got is stub


def test_state_transitions():
    garmin_state.set_logging_in()
    assert garmin_state.state == "logging_in"
    garmin_state.set_awaiting_mfa()
    assert garmin_state.state == "awaiting_mfa"
    garmin_state.set_ok("Jane Doe")
    assert garmin_state.state == "ok"
    assert garmin_state.garmin_display_name == "Jane Doe"
    garmin_state.set_error("boom")
    assert garmin_state.state == "error"
    assert garmin_state.error == "boom"


@pytest.mark.asyncio
async def test_submit_mfa_code_unblocks_get():
    garmin_state.submit_mfa_code("123456")
    got = await garmin_state.get_mfa_code(timeout=1.0)
    assert got == "123456"


@pytest.mark.asyncio
async def test_submit_mfa_code_overwrites_stale():
    garmin_state.submit_mfa_code("000000")
    garmin_state.submit_mfa_code("654321")
    got = await garmin_state.get_mfa_code(timeout=1.0)
    assert got == "654321"


@pytest.mark.asyncio
async def test_session_is_reused_instead_of_logging_in_each_time(monkeypatch):
    """Building an adapter is a login call to Garmin: once, not per request."""
    calls = {"resume": 0}
    sentinel = object()

    async def fake_resume():
        calls["resume"] += 1
        garmin_adapter._remember(sentinel)
        return sentinel

    monkeypatch.setattr(garmin_adapter, "resume_if_possible", fake_resume)
    assert await garmin_adapter.get_adapter() is sentinel
    assert await garmin_adapter.get_adapter() is sentinel
    assert calls["resume"] == 1
    # an explicit refresh rebuilds it
    await garmin_adapter.get_adapter(refresh=True)
    assert calls["resume"] == 2
    garmin_adapter.forget_adapter()


@pytest.mark.asyncio
async def test_saved_credentials_are_tried_once_per_outage(tmp_db, monkeypatch):
    from cryptography.fernet import Fernet

    from app import settings as settings_module
    from app.repositories import credentials as creds_repo

    monkeypatch.setattr(
        settings_module.settings, "encryption_key", Fernet.generate_key().decode()
    )
    await creds_repo.save("me@example.com", "pw")
    attempts = []

    async def no_tokens():
        return None

    async def failing_login(email, password, *, interactive=True, use_tokens=True):
        attempts.append((email, interactive))
        raise RuntimeError("mfa_required")

    monkeypatch.setattr(garmin_adapter, "resume_if_possible", no_tokens)
    monkeypatch.setattr(garmin_adapter, "login", failing_login)
    for _ in range(3):
        with pytest.raises(garmin_adapter.NotAuthenticatedError):
            await garmin_adapter.get_adapter()
    assert attempts == [("me@example.com", False)]
