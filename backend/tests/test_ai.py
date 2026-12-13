"""AI key settings, the recalculation of the plan, and the provider clients."""
import asyncio
import json
from datetime import date, timedelta

import httpx
import pytest
from cryptography.fernet import Fernet

from app import settings as settings_module
from app.ai import provider as provider_module
from app.ai import replan
from app.ai.anthropic_client import accepts_effort, request_for
from app.ai.openai_client import ask_openai
from app.ai.provider import AiCall, AiFailure, provider_of_key
from app.db import connect
from app.routers import ai as ai_router

TODAY = date(2026, 6, 10)  # a Wednesday
KEY = "sk-ant-" + "a" * 40 + "wxyz"


@pytest.fixture(autouse=True)
def _encryption_key(monkeypatch):
    monkeypatch.setattr(
        settings_module.settings, "encryption_key", Fernet.generate_key().decode()
    )
    monkeypatch.setattr(replan, "_today", lambda: TODAY)


async def _seed(tmp_db) -> None:
    """Two weeks: last week (one run done) and this week (sessions ahead)."""
    structure = json.dumps({
        "kind": "easy", "total_distance_km": 10.0,
        "steps": [{"type": "active", "distance_m": 10000,
                   "target": {"kind": "hr_zone", "zone": "Z2"}}],
    })
    async with connect(tmp_db) as c:
        await c.execute(
            "INSERT INTO plans (id, name, race_date, race_name, goal_time, target_pace, "
            "vma_kmh, hr_max, zones_json) VALUES (1, 'p', '2026-10-04', 'r', '3h40', "
            "'5:10', 15.5, 199, '{}')"
        )
        await c.execute(
            "INSERT INTO weeks (id, plan_id, number, start_date, end_date, phase, planned_km) "
            "VALUES (1, 1, 1, '2026-06-01', '2026-06-07', 'Base', 10), "
            "       (2, 1, 2, '2026-06-08', '2026-06-14', 'Base', 32.2)"
        )
        rows = [
            (1, 1, 2, "2026-06-02", "easy", 10.0, "Footing 10 km", structure, "done"),
            (2, 2, 4, "2026-06-11", "easy", 10.0, "Footing 10 km", structure, "planned"),
            (3, 2, 5, "2026-06-12", "rest", None, "Repos", None, "planned"),
            (4, 2, 6, "2026-06-13", "long_run", 22.2, "Sortie longue", structure, "skipped"),
            (5, 2, 7, "2026-06-14", "race", 42.2, "Course", structure, "planned"),
        ]
        for r in rows:
            await c.execute(
                "INSERT INTO workouts (id, week_id, day_of_week, date, original_date, kind, "
                "distance_km, description, structure_json, status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (r[0], r[1], r[2], r[3], r[3], *r[4:]),
            )
        await c.execute(
            "INSERT INTO activities (id, workout_id, start_time, type, distance_m, duration_s, "
            "avg_pace_s_per_km, avg_hr, local_date, match_source) VALUES "
            "('A1', 1, '2026-06-02T06:00:00+00:00', 'running', 10100, 3300, 327, 150, "
            "'2026-06-02', 'auto')"
        )
        await c.commit()


def _step(**over) -> dict:
    step = {
        "type": "active", "distance_m": 8000, "duration_s": None, "target_kind": "pace_range",
        "pace": None, "pace_min": "5:40", "pace_max": "6:00", "hr_zone": None,
        "hr_min": None, "hr_max": None, "effort": None, "note": None,
    }
    step.update(over)
    return step


def _answer(**over) -> dict:
    change = {
        "workout_id": 2, "reason": "Heart rate ran high last week.", "kind": "easy",
        "distance_km": 8, "description": "Footing 8 km très souple",
        "steps": [{"repeat": 1, "children": [_step()]}],
    }
    change.update(over)
    return {"summary": "Slightly lighter week.", "changes": [change]}


# ── settings ────────────────────────────────────────────────────────────
async def test_key_is_saved_encrypted_and_never_returned(client, tmp_db):
    r = await client.get("/api/settings/ai")
    assert r.json()["configured"] is False

    r = await client.put("/api/settings/ai", json={"api_key": KEY, "model": None, "base_url": None})
    assert r.status_code == 200
    body = r.json()
    assert body["configured"] is True
    assert body["provider"] == "anthropic"
    assert body["key_hint"] == "wxyz"
    assert KEY not in r.text

    async with connect(tmp_db) as c:
        row = await (await c.execute("SELECT key_encrypted FROM ai_settings")).fetchone()
    assert KEY.encode() not in bytes(row[0])

    # options change without sending the key again
    r = await client.put("/api/settings/ai", json={"model": "claude-sonnet-5-5", "base_url": None})
    assert r.json()["model"] == "claude-sonnet-5-5"
    assert r.json()["key_hint"] == "wxyz"

    r = await client.delete("/api/settings/ai")
    assert r.json() == {"ok": True}
    assert (await client.get("/api/settings/ai")).json()["configured"] is False


async def test_settings_validation(client, tmp_db):
    r = await client.put("/api/settings/ai", json={"model": None, "base_url": None})
    assert r.status_code == 422 and r.json()["detail"]["error"]["code"] == "no_key"
    r = await client.put("/api/settings/ai", json={"api_key": "short", "model": None, "base_url": None})
    assert r.json()["detail"]["error"]["code"] == "bad_key_format"
    r = await client.put(
        "/api/settings/ai",
        json={"api_key": KEY, "model": None, "base_url": "http://example.com/v1"},
    )
    assert r.json()["detail"]["error"]["code"] == "bad_base_url"
    r = await client.put(
        "/api/settings/ai",
        json={"api_key": "gsk_" + "b" * 40, "model": None, "base_url": "https://example.com/v1/"},
    )
    assert r.json()["provider"] == "openai"
    assert r.json()["base_url"] == "https://example.com/v1"


async def test_unreadable_key_is_reported(client, tmp_db, monkeypatch):
    await client.put("/api/settings/ai", json={"api_key": KEY, "model": None, "base_url": None})
    monkeypatch.setattr(
        settings_module.settings, "encryption_key", Fernet.generate_key().decode()
    )
    r = await client.post("/api/settings/ai/test")
    assert r.status_code == 409
    assert r.json()["detail"]["error"]["code"] == "unreadable_key"


# ── recalculation ───────────────────────────────────────────────────────
async def _wait_done(client) -> dict:
    for _ in range(100):
        proposal = (await client.get("/api/plan/proposal")).json()
        if proposal["status"] != "running":
            return proposal
        await asyncio.sleep(0.01)
    raise AssertionError("still running")


async def test_recalculate_needs_a_key(client, tmp_db):
    await _seed(tmp_db)
    r = await client.post("/api/plan/recalculate", json={"note": None, "lang": "fr"})
    assert r.status_code == 409 and r.json()["detail"]["error"]["code"] == "no_key"


async def test_recalculate_apply_and_revert(client, tmp_db, monkeypatch):
    await _seed(tmp_db)
    await client.put("/api/settings/ai", json={"api_key": KEY, "model": None, "base_url": None})
    calls: list[AiCall] = []

    async def fake_ask(call: AiCall) -> dict:
        calls.append(call)
        answer = _answer()
        # also tries sessions it may not touch: done, skipped, the race, unknown
        for wid in (1, 4, 5, 999):
            answer["changes"].append({**answer["changes"][0], "workout_id": wid})
        # and a rest day turned into a session
        answer["changes"].append({
            **answer["changes"][0], "workout_id": 3, "distance_km": 5,
            "description": "Footing 5 km", "reason": "Spread the load.",
            "steps": [{"repeat": 1, "children": [_step(distance_m=5000)]}],
        })
        return answer

    monkeypatch.setattr(ai_router, "ask", fake_ask)
    r = await client.post("/api/plan/recalculate", json={"note": "mollet douloureux", "lang": "fr"})
    assert r.status_code == 202 and r.json()["status"] == "running"
    proposal = await _wait_done(client)
    assert proposal["status"] == "ready"
    assert [ch["workout_id"] for ch in proposal["changes"]] == [2, 3]
    assert proposal["changes"][0]["before"]["distance_km"] == 10.0
    assert proposal["changes"][0]["after"]["structure"]["steps"][0]["target"] == {
        "kind": "pace_range", "min": "5:40", "max": "6:00",
    }

    # what the model was given: the key, the history with the real run, the note
    call = calls[0]
    assert call.api_key == KEY
    sent = json.loads(call.user)
    assert sent["note_from_the_runner"] == "mollet douloureux"
    assert sent["recent_weeks"][0]["sessions"][0]["run"]["distance_km"] == 10.1
    assert {u["workout_id"] for u in sent["upcoming"] if "fixed" not in u} == {2, 3}
    assert "French" in call.system
    assert KEY not in call.user and KEY not in call.system

    # apply one of the two
    r = await client.post(f"/api/plan/proposal/{proposal['id']}/apply", json={"workout_ids": [2]})
    assert r.status_code == 200 and r.json()["status"] == "applied"
    assert [ch["workout_id"] for ch in r.json()["changes"]] == [2]
    async with connect(tmp_db) as c:
        w = await (await c.execute("SELECT * FROM workouts WHERE id = 2")).fetchone()
        week = await (await c.execute("SELECT planned_km FROM weeks WHERE id = 2")).fetchone()
        rest = await (await c.execute("SELECT kind FROM workouts WHERE id = 3")).fetchone()
    assert w["distance_km"] == 8.0 and w["description"] == "Footing 8 km très souple"
    assert json.loads(w["structure_json"])["total_distance_km"] == 8.0
    assert week[0] == 72.4  # 8 + 22.2 + 42.2
    assert rest[0] == "rest"

    r = await client.post(f"/api/plan/proposal/{proposal['id']}/apply")
    assert r.status_code == 409

    r = await client.post(f"/api/plan/proposal/{proposal['id']}/revert")
    assert r.status_code == 200 and r.json()["status"] == "reverted"
    async with connect(tmp_db) as c:
        w = await (await c.execute("SELECT * FROM workouts WHERE id = 2")).fetchone()
        week = await (await c.execute("SELECT planned_km FROM weeks WHERE id = 2")).fetchone()
    assert w["distance_km"] == 10.0 and w["description"] == "Footing 10 km"
    assert week[0] == 74.4


async def test_stale_proposal_is_refused(client, tmp_db, monkeypatch):
    await _seed(tmp_db)
    await client.put("/api/settings/ai", json={"api_key": KEY, "model": None, "base_url": None})

    async def fake_ask(call: AiCall) -> dict:
        return _answer()

    monkeypatch.setattr(ai_router, "ask", fake_ask)
    await client.post("/api/plan/recalculate", json={"note": None, "lang": "en"})
    proposal = await _wait_done(client)
    async with connect(tmp_db) as c:
        await c.execute("UPDATE workouts SET status = 'done' WHERE id = 2")
        await c.commit()
    r = await client.post(f"/api/plan/proposal/{proposal['id']}/apply")
    assert r.status_code == 409 and r.json()["detail"]["error"]["code"] == "stale"
    async with connect(tmp_db) as c:
        w = await (await c.execute("SELECT distance_km FROM workouts WHERE id = 2")).fetchone()
    assert w[0] == 10.0


async def test_failed_call_and_discard(client, tmp_db, monkeypatch):
    await _seed(tmp_db)
    await client.put("/api/settings/ai", json={"api_key": KEY, "model": None, "base_url": None})

    async def failing(call: AiCall) -> dict:
        raise AiFailure("quota")

    monkeypatch.setattr(ai_router, "ask", failing)
    await client.post("/api/plan/recalculate", json={"note": None, "lang": "fr"})
    proposal = await _wait_done(client)
    assert proposal["status"] == "failed" and proposal["error_code"] == "quota"
    r = await client.delete(f"/api/plan/proposal/{proposal['id']}")
    assert r.json() == {"ok": True}
    assert (await client.get("/api/plan/proposal")).json() is None


async def test_nothing_to_recalculate_when_the_plan_is_over(client, tmp_db, monkeypatch):
    await _seed(tmp_db)
    await client.put("/api/settings/ai", json={"api_key": KEY, "model": None, "base_url": None})
    monkeypatch.setattr(replan, "_today", lambda: TODAY + timedelta(days=30))
    r = await client.post("/api/plan/recalculate", json={"note": None, "lang": "fr"})
    assert r.status_code == 409
    assert r.json()["detail"]["error"]["code"] == "nothing_to_recalculate"


def test_clean_answer_drops_invalid_sessions():
    changeable = {2: {"workout_id": 2, "week_id": 2, "date": "2026-06-11", "week_number": 2,
                      "kind": "easy", "distance_km": 10.0, "description": "Footing 10 km"}}
    # a pace that is not a pace
    bad = _answer(steps=[{"repeat": 1, "children": [_step(pace_min="fast")]}])
    assert replan.clean_answer(bad, changeable)[1] == []
    # no steps at all
    assert replan.clean_answer(_answer(steps=[]), changeable)[1] == []
    # absurd distance
    assert replan.clean_answer(_answer(distance_km=120), changeable)[1] == []
    # identical to what is planned: not a change
    same = _answer(distance_km=10, description="Footing 10 km")
    assert replan.clean_answer(same, changeable)[1] == []
    # intervals become a repeat block
    intervals = _answer(kind="intervals", steps=[
        {"repeat": 1, "children": [_step(type="warmup", distance_m=2000, target_kind="none")]},
        {"repeat": 6, "children": [
            _step(distance_m=800, target_kind="pace", pace="4:10"),
            _step(type="recovery", distance_m=None, duration_s=90, target_kind="none"),
        ]},
    ])
    steps = replan.clean_answer(intervals, changeable)[1][0]["after"]["structure"]["steps"]
    assert steps[1]["type"] == "interval_set" and steps[1]["reps"] == 6
    # rest
    rest = _answer(kind="rest", distance_km=0, description="Repos", steps=[])
    after = replan.clean_answer(rest, changeable)[1][0]["after"]
    assert after == {"kind": "rest", "distance_km": None, "description": "Repos", "structure": None}
    with pytest.raises(ValueError):
        replan.clean_answer({"summary": "", "changes": []}, changeable)


# ── providers ───────────────────────────────────────────────────────────
def test_provider_of_key():
    assert provider_of_key("sk-ant-api03-xyz") == "anthropic"
    assert provider_of_key("gsk_abc") == "openai"


def test_anthropic_request_shape():
    call = AiCall(api_key=KEY, base_url=None, model=None, system="s", user="u",
                  schema=replan.ANSWER_SCHEMA)
    req = request_for(call)
    assert req["model"] == "claude-opus-5-5"
    assert req["output_config"]["effort"] == "high"
    assert req["output_config"]["format"]["type"] == "json_schema"
    assert req["fallbacks"] == "default"
    assert "thinking" not in req and "temperature" not in req
    old = request_for(AiCall(api_key=KEY, base_url=None, model="claude-haiku-4-5",
                             system="s", user="u", schema={}))
    assert "effort" not in old["output_config"] and "fallbacks" not in old
    assert accepts_effort("claude-sonnet-4-6") and not accepts_effort("my-proxy-model")


def test_answer_schema_is_strict():
    """Every object closed and every property required (structured outputs)."""
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(replan.ANSWER_SCHEMA)


async def test_openai_client():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "stop",
            "message": {"content": 'Here you go: {"summary": "ok", "changes": []}'},
        }]})

    call = AiCall(api_key="gsk_test", base_url="https://ai.example/v1", model="m",
                  system="s", user="u", schema={"type": "object"})
    data = await ask_openai(call, transport=httpx.MockTransport(handler))
    assert data == {"summary": "ok", "changes": []}
    assert seen["url"] == "https://ai.example/v1/chat/completions"
    assert seen["auth"] == "Bearer gsk_test"
    assert seen["body"]["model"] == "m"

    for status, code in ((401, "bad_key"), (429, "quota"), (404, "bad_model"), (500, "unreachable")):
        with pytest.raises(AiFailure) as e:
            await ask_openai(call, transport=httpx.MockTransport(
                lambda request, s=status: httpx.Response(s)))
        assert e.value.code == code


async def test_ask_times_out_as_unreachable(monkeypatch):
    monkeypatch.setattr(provider_module, "DEADLINE_S", 0.01)

    async def slow(call):
        await asyncio.sleep(1)

    from app.ai import openai_client
    monkeypatch.setattr(openai_client, "ask_openai", slow)
    with pytest.raises(AiFailure) as e:
        await provider_module.ask(AiCall(api_key="gsk_x", base_url=None, model=None,
                                         system="s", user="u", schema={}))
    assert e.value.code == "unreachable"


def _sse(events: list[dict]) -> bytes:
    return "".join(
        f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events
    ).encode()


def _stream_events(text: str, stop_reason: str = "end_turn") -> list[dict]:
    usage = {"input_tokens": 10, "output_tokens": 5}
    return [
        {"type": "message_start", "message": {
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [], "stop_reason": None, "stop_sequence": None, "usage": usage}},
        {"type": "content_block_start", "index": 0,
         "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0,
         "delta": {"type": "text_delta", "text": text}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": stop_reason, "stop_sequence": None},
         "usage": {"output_tokens": 5}},
        {"type": "message_stop"},
    ]


async def test_anthropic_client_through_the_sdk():
    """The real SDK against a fake server: the request it sends and the
    answer it reads."""
    import anthropic
    import httpx2

    from app.ai.anthropic_client import ask_anthropic

    seen = {}

    def ok(request: httpx2.Request) -> httpx2.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("authorization")
        seen["beta"] = request.headers.get("anthropic-beta")
        seen["body"] = json.loads(request.content)
        return httpx2.Response(
            200, headers={"content-type": "text/event-stream"},
            content=_sse(_stream_events('{"summary": "ok", "changes": []}')),
        )

    def client_for(handler):
        return anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler))

    call = AiCall(api_key=KEY, base_url=None, model=None, system="sys", user="usr",
                  schema=replan.ANSWER_SCHEMA)
    data = await ask_anthropic(call, http_client=client_for(ok))
    assert data == {"summary": "ok", "changes": []}
    assert seen["url"].startswith("https://api.anthropic.com/v1/messages")
    assert seen["key"] == f"Bearer {KEY}"
    assert "server-side-fallback-2026-07-01" in seen["beta"]
    body = seen["body"]
    assert body["model"] == "claude-opus-5-5" and body["stream"] is True
    assert body["fallbacks"] == "default"
    assert body["output_config"]["effort"] == "high"
    assert body["output_config"]["format"]["schema"]["required"] == ["summary", "changes"]
    assert body["system"] == "sys"

    def refusal(request):
        return httpx2.Response(
            200, headers={"content-type": "text/event-stream"},
            content=_sse(_stream_events("", stop_reason="refusal")),
        )

    def status(code, kind):
        return lambda request: httpx2.Response(
            code, json={"type": "error", "error": {"type": kind, "message": "m"}})

    cases = [
        (refusal, "refused"),
        (status(401, "authentication_error"), "bad_key"),
        (status(429, "rate_limit_error"), "quota"),
        (status(404, "not_found_error"), "bad_model"),
        (status(400, "invalid_request_error"), "bad_model"),
        (status(529, "overloaded_error"), "unreachable"),
    ]
    for handler, code in cases:
        with pytest.raises(AiFailure) as e:
            await ask_anthropic(call, http_client=client_for(handler))
        assert e.value.code == code, code
