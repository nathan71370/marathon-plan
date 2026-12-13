# backend/tests/test_ics_api.py
"""5 tests for GET /api/ics/plan.ics."""
from pathlib import Path

import pytest
from app import settings as settings_module

FIXTURE = Path(__file__).parent / "fixtures" / "plan_marathon_lyon_final.xlsx"


async def test_no_token_param_returns_401(client):
    """Missing ?token → 401."""
    r = await client.get("/api/ics/plan.ics")
    assert r.status_code == 401


async def test_wrong_token_returns_401(client, monkeypatch):
    """Wrong token → 401 even when ics_token is configured."""
    monkeypatch.setattr(settings_module.settings, "ics_token", "correct-token")
    r = await client.get("/api/ics/plan.ics?token=wrong-token")
    assert r.status_code == 401


async def test_empty_ics_token_always_rejects(client, monkeypatch):
    """Empty ics_token in settings → always 401 (safety)."""
    monkeypatch.setattr(settings_module.settings, "ics_token", "")
    r = await client.get("/api/ics/plan.ics?token=anything")
    assert r.status_code == 401


async def test_valid_token_no_plan_returns_404(client, monkeypatch):
    """Valid token but no plan seeded → 404."""
    monkeypatch.setattr(settings_module.settings, "ics_token", "secret")
    r = await client.get("/api/ics/plan.ics?token=secret")
    assert r.status_code == 404


async def test_valid_token_with_plan_returns_ics(client, tmp_db, monkeypatch):
    """Valid token + seeded plan → 200 with text/calendar content."""
    from scripts.seed_from_xlsx import seed

    await seed(FIXTURE, tmp_db)
    monkeypatch.setattr(settings_module.settings, "ics_token", "secret")
    r = await client.get("/api/ics/plan.ics?token=secret")
    assert r.status_code == 200
    ct = r.headers["content-type"]
    assert "text/calendar" in ct
    assert "utf-8" in ct
    assert "BEGIN:VCALENDAR" in r.text
    assert "END:VCALENDAR" in r.text
    cc = r.headers.get("cache-control", "")
    assert "private" in cc
    assert "max-age=60" in cc
    cd = r.headers.get("content-disposition", "")
    assert "plan.ics" in cd
