import json
from datetime import date

import pytest

from app.db import connect
from app.services import estimate as est
from app.services import tuneup

TODAY = date(2026, 12, 13)
BODY = {
    "race_name": "Lakeside Marathon", "race_date": "2027-04-11", "distance_km": 42.2,
    "goal_time_s": 13500, "vma_kmh": 15.0, "pr": None,
    "hr_max": 190, "weekly_km": 35, "run_days": [2, 4, 6, 7], "long_run_day": 7, "lang": "en",
}


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    from app.routers import plan as plan_router
    monkeypatch.setattr(plan_router, "today_local", lambda: TODAY)


@pytest.fixture
async def plan(client):
    assert (await client.post("/api/plan", json=BODY)).status_code == 201
    return (await client.get("/api/plan")).json()


def week_of(plan: dict, day: str) -> dict:
    return next(w for w in plan["weeks"] if w["start_date"] <= day <= w["end_date"])


def test_sessions_get_lighter_around_the_race():
    assert tuneup.lighter_session("rest", None, -2, 10, "en") is None
    assert tuneup.lighter_session("tempo", 10, -1, 10, "en")["kind"] == "footing_souple"
    easy = tuneup.lighter_session("intervals", 12, -3, 10, "en")
    assert (easy["kind"], easy["distance_km"]) == ("easy", 7.0)
    assert tuneup.lighter_session("easy", 10, -4, 10, "en")["distance_km"] == 8.0
    # the day after: a short jog after a 10 km, nothing after a half
    assert tuneup.lighter_session("long_run", 24, 1, 10, "en")["distance_km"] == 6.0
    assert tuneup.lighter_session("long_run", 24, 1, 21.1, "en")["kind"] == "rest"
    assert tuneup.lighter_session("long_run", 24, 2, 21.1, "en")["distance_km"] == 12.0


def test_target_pace_follows_the_vma():
    # 15 km/h of VMA: 90 % over 10 km → 13.5 km/h → 4:27/km
    assert tuneup.target_pace_s(15.0, 10) == pytest.approx(3600 / 13.5)
    assert tuneup.target_pace_s(15.0, 21.1) == pytest.approx(3600 / (15 * 0.84), rel=0.001)


def test_run_time_reads_the_matched_run():
    assert tuneup.run_time_s(10, 10080, 2700) == 2700          # the watch read a little long
    assert tuneup.run_time_s(10, 13000, 3900) == 3000          # warm-up inside: its pace over 10 km
    assert tuneup.run_time_s(10, 3000, 900) is None            # not the race
    assert tuneup.run_time_s(21.1, 21150, 6000) == 6000


async def test_add_makes_the_week_lighter_and_remove_puts_it_back(client, plan):
    day = "2027-02-21"  # a Sunday: the long-run day
    before = week_of(plan, day)
    r = await client.post("/api/plan/tune-ups", json={"date": day, "distance_km": 21.1, "lang": "en"})
    assert r.status_code == 201
    after = week_of((await client.get("/api/plan")).json(), day)
    by_day = {w["date"]: w for w in after["workouts"]}
    race = by_day[day]
    assert race["kind"] == "tuneup_race" and race["distance_km"] == 21.1
    assert "Tune-up race" in race["description"] and "4:46/km" in race["description"]
    assert race["structure"]["steps"][0]["distance_m"] == 21097
    assert by_day["2027-02-20"]["kind"] == "footing_souple"       # the day before: a shakeout
    assert all(w["kind"] in ("easy", "rest", "footing_souple", "tuneup_race") for w in after["workouts"])
    hard_before = sum(w["distance_km"] or 0 for w in before["workouts"] if w["date"] != day)
    hard_after = sum(w["distance_km"] or 0 for w in after["workouts"] if w["date"] != day)
    assert hard_after < hard_before
    assert after["planned_km"] == pytest.approx(sum(w["distance_km"] or 0 for w in after["workouts"]), abs=0.1)
    assert after["notes"] == "Tune-up race (21.1 km): lighter week."

    listed = (await client.get("/api/plan/tune-ups")).json()
    assert len(listed) == 1
    t = listed[0]
    assert (t["date"], t["distance_km"], t["week_number"]) == (day, 21.1, after["number"])
    assert t["target_pace"] == "4:46" and t["result_s"] is None and t["removable"] is True

    assert (await client.delete(f"/api/plan/tune-ups/{t['id']}")).status_code == 200
    restored = week_of((await client.get("/api/plan")).json(), day)
    strip = lambda w: [(x["kind"], x["distance_km"], x["description"], x["structure"]) for x in w["workouts"]]  # noqa: E731
    assert strip(restored) == strip(before)
    assert restored["planned_km"] == before["planned_km"] and restored["notes"] == before["notes"]
    assert (await client.get("/api/plan/tune-ups")).json() == []


async def test_the_day_after_a_sunday_race_is_in_the_next_week(client, plan):
    # Run days Tue/Thu/Sat/Sun: add a Monday run to see it change.
    async with connect() as c:
        await c.execute(
            "UPDATE workouts SET kind = 'easy', distance_km = 9, description = '9 km' WHERE date = '2027-02-22'"
        )
        await c.commit()
    await client.post("/api/plan/tune-ups", json={"date": "2027-02-21", "distance_km": 10, "lang": "fr"})
    monday = next(
        w for w in week_of((await client.get("/api/plan")).json(), "2027-02-22")["workouts"]
        if w["date"] == "2027-02-22"
    )
    assert (monday["kind"], monday["distance_km"]) == ("easy", 6.0)


async def test_refusals(client, plan):
    post = lambda **b: client.post("/api/plan/tune-ups", json={"distance_km": 10, "lang": "fr", **b})  # noqa: E731
    code = lambda r: r.json()["detail"]["error"]["code"]  # noqa: E731
    assert code(await post(date="2026-12-01")) == "tuneup_in_past"
    assert code(await post(date="2027-04-04")) == "tuneup_too_late"
    assert code(await post(date="2027-02-21", distance_km=42)) == "tuneup_too_long"
    assert code(await post(date="2026-12-13")) == "tuneup_outside_plan"   # the plan starts tomorrow
    assert (await post(date="2027-02-21")).status_code == 201
    assert code(await post(date="2027-02-21")) == "tuneup_day_taken"
    assert code(await post(date="2027-02-18")) == "tuneup_week_taken"
    t = (await client.get("/api/plan/tune-ups")).json()[0]
    r = await client.put(f"/api/plan/tune-ups/{t['id']}/result", json={"time_s": 2700})
    assert r.status_code == 409 and code(r) == "tuneup_not_run"
    assert (await client.delete("/api/plan/tune-ups/999")).status_code == 404


async def test_result_typed_or_read_from_the_run(client, plan, monkeypatch):
    day = "2027-02-21"
    await client.post("/api/plan/tune-ups", json={"date": day, "distance_km": 10, "lang": "fr"})
    t = (await client.get("/api/plan/tune-ups")).json()[0]
    from app.routers import plan as plan_router
    monkeypatch.setattr(plan_router, "today_local", lambda: date(2027, 2, 22))

    # the matched run gives the time
    async with connect() as c:
        await c.execute(
            "INSERT INTO activities (id, workout_id, start_time, type, distance_m, duration_s, "
            "avg_pace_s_per_km, local_date) VALUES ('a1', ?, '2027-02-21T09:00:00', 'running', 10060, 2712, 270, ?)",
            (t["workout_id"], day),
        )
        await c.commit()
    t = (await client.get("/api/plan/tune-ups")).json()[0]
    assert (t["result_s"], t["result_source"], t["removable"]) == (2712, "run", False)
    assert (await client.delete(f"/api/plan/tune-ups/{t['id']}")).status_code == 409

    # the time typed by hand wins
    assert (await client.put(f"/api/plan/tune-ups/{t['id']}/result", json={"time_s": 2690})).status_code == 200
    t = (await client.get("/api/plan/tune-ups")).json()[0]
    assert (t["result_s"], t["result_source"]) == (2690, "manual")
    await client.put(f"/api/plan/tune-ups/{t['id']}/result", json={"time_s": None})
    assert (await client.get("/api/plan/tune-ups")).json()[0]["result_source"] == "run"


def test_a_race_result_re_anchors_the_estimate():
    sessions = [(date(2027, 2, 2), 14.0), (date(2027, 2, 9), 14.2), (date(2027, 2, 25), 15.4)]
    races = [(date(2027, 2, 21), 15.0)]
    # before the race: the sessions alone
    assert est.estimate_on(sessions, date(2027, 2, 20), 42.195, races) == (est.race_time_s(14.1, 42.195), 2)
    # the day of the race: the race alone, earlier sessions no longer count
    assert est.estimate_on(sessions, date(2027, 2, 21), 42.195, races) == (est.race_time_s(15.0, 42.195), 0)
    # later sessions blend in, the race weighing two
    seconds, used = est.estimate_on(sessions, date(2027, 2, 26), 42.195, races)
    assert used == 1 and seconds == est.race_time_s((15.0 * 2 + 15.4) / 3, 42.195)
    # out of the window: forgotten
    assert est.estimate_on([], date(2027, 4, 10), 42.195, races) is None
    assert est.race_vma(10, 2700) == pytest.approx(10 / 0.75 / 0.90)
    assert est.race_vma(10, 60) is None


async def test_estimate_endpoint_uses_the_result(client, plan, monkeypatch):
    await client.post("/api/plan/tune-ups", json={"date": "2027-02-21", "distance_km": 10, "lang": "fr"})
    t = (await client.get("/api/plan/tune-ups")).json()[0]
    from app.routers import plan as plan_router
    monkeypatch.setattr(plan_router, "today_local", lambda: date(2027, 2, 22))
    await client.put(f"/api/plan/tune-ups/{t['id']}/result", json={"time_s": 2700})

    data = await est.race_estimate(date(2027, 2, 22))
    expected = est.race_time_s(est.race_vma(10, 2700), 42.195)
    assert data["estimate_s"] == expected and data["sessions"] == 0
    assert data["tuneup"] == {"date": "2027-02-21", "distance_km": 10.0, "time_s": 2700}
    assert data["previous_s"] is None
    assert [w["estimate_s"] for w in data["weeks"]][-2:] == [expected, expected]
    assert (await est.race_estimate(date(2027, 2, 20)))["tuneup"] is None


async def test_ai_recalculation_leaves_the_race_alone(client, plan, monkeypatch):
    from app.ai import replan
    await client.post("/api/plan/tune-ups", json={"date": "2027-02-21", "distance_km": 10, "lang": "fr"})
    monkeypatch.setattr(replan, "_today", lambda: TODAY)
    context = await replan.load_context()
    item = next(i for i in context["document"]["upcoming"] if i["date"] == "2027-02-21")
    assert item["fixed"] == "tune-up race" and item["workout_id"] not in context["changeable"]
    assert json.dumps(item)  # serialisable
