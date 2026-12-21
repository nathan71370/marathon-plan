import json
from datetime import date

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import connect, init_db
from app.engine.generator import _race_fraction
from app.services import estimate as est

HR_MAX = 190
PACE_STRUCT = json.dumps({"kind": "tempo", "total_distance_km": 10, "steps": [
    {"type": "warmup", "distance_m": 2000, "target": {"kind": "hr_zone", "zone": "Z2"}},
    {"type": "interval_set", "reps": 2, "children": [
        {"type": "active", "distance_m": 3000, "target": {"kind": "pace_range", "min": "4:30", "max": "4:45"}},
        {"type": "recovery", "duration_s": 120, "target": {"kind": "effort", "label": "souple"}},
    ]},
]})
EASY_STRUCT = json.dumps({"kind": "easy", "total_distance_km": 10, "steps": [
    {"type": "active", "distance_m": 10000, "target": {"kind": "hr_zone", "zone": "Z2"}},
]})


def laps(pace: int, hr: int, n: int = 6) -> list[dict]:
    """Two easy laps, then `n` kilometre laps of work."""
    easy = [{"km": i + 1, "pace_s_per_km": 380, "avg_hr": 130, "duration_s": 380} for i in range(2)]
    work = [{"km": i + 3, "pace_s_per_km": pace, "avg_hr": hr, "duration_s": pace} for i in range(n)]
    return easy + work


def test_vma_share_follows_the_plan_zones():
    assert est.vma_share(0.50) == 0.62
    assert est.vma_share(0.75) == pytest.approx(0.74)
    assert est.vma_share(0.875) == pytest.approx(0.88)
    assert est.vma_share(1.2) == 1.0


def test_parse_race_time_and_pace():
    assert est.parse_race_time("3:45:00") == 13500
    assert est.parse_race_time("3h40") == 13200
    assert est.parse_race_time("45:30") == 2730
    assert est.parse_race_time("") is None
    assert est.parse_pace("5:10/km") == 310
    assert est.parse_pace("") is None
    assert est.official_distance(42.2) == 42.195
    assert est.official_distance(10) == 10


def test_session_vma_uses_only_sustained_effort_laps():
    # 13.33 km/h (4:30/km) at 87.5 % of HR max = 88 % of VMA → 15.15 km/h
    vma = est.session_vma(laps(270, round(HR_MAX * 0.875)), HR_MAX)
    assert vma == pytest.approx(13.333 / 0.88, rel=0.01)
    # same pace with a lower heart rate: fitter
    assert est.session_vma(laps(270, 155), HR_MAX) > vma


def test_session_vma_refuses_thin_data():
    assert est.session_vma(laps(270, 166, n=2), HR_MAX) is None      # under ten minutes
    assert est.session_vma(laps(270, 120), HR_MAX) is None           # never above easy effort
    no_hr = [{"km": i, "pace_s_per_km": 270, "avg_hr": None} for i in range(6)]
    assert est.session_vma(no_hr, HR_MAX) is None
    short = [{"km": i, "pace_s_per_km": 220, "avg_hr": 175, "duration_s": 90} for i in range(12)]
    assert est.session_vma(short, HR_MAX) is None                    # short repeats


def test_session_vma_without_laps_takes_the_whole_run():
    vma = est.session_vma([], HR_MAX, duration_s=2700, distance_m=10000, avg_hr=166)
    assert vma == pytest.approx(13.333 / est.vma_share(166 / HR_MAX), rel=0.01)
    assert est.session_vma([], HR_MAX, duration_s=2700, distance_m=10000, avg_hr=None) is None


def test_old_laps_without_duration_count_as_one_kilometre():
    old = [{"km": i, "pace_s_per_km": 270, "avg_hr": 166} for i in range(6)]
    assert est.session_vma(old, HR_MAX) == pytest.approx(est.session_vma(laps(270, 166), HR_MAX))


def test_estimate_on_keeps_the_last_sessions_of_the_window():
    sessions = [(date(2026, 3, 1), 14.0), (date(2026, 4, 1), 15.0), (date(2026, 4, 8), 16.0)]
    # 1 March is more than six weeks before 20 April
    seconds, used = est.estimate_on(sessions, date(2026, 4, 20), 42.195)
    assert used == 2
    assert seconds == est.race_time_s(15.5, 42.195)
    assert est.estimate_on(sessions, date(2026, 4, 5), 42.195)[1] == 2
    assert est.estimate_on(sessions, date(2026, 2, 1), 42.195) is None
    assert est.race_time_s(15.0, 42.195) == round(42.195 / (15.0 * _race_fraction(42.195)) * 3600)


@pytest.fixture
async def client(tmp_path, monkeypatch):
    from app.settings import settings as s
    monkeypatch.setattr(s, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(s, "encryption_key", "7tLKEI6iOe2RtG6yV5NrSujMvpXCvxhU0Q3QMzfFVYw=")
    monkeypatch.setattr(s, "auth_token", "")
    monkeypatch.setattr(s, "scheduler_enabled", False)
    await init_db()
    from app.main import create_app
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        async with app.router.lifespan_context(app):
            yield c


async def _seed(goal: str = "3:45:00", race: bool = True):
    async with connect() as c:
        await c.execute(
            "INSERT INTO plans(id,name,race_date,race_name,goal_time,target_pace,vma_kmh,hr_max,zones_json) "
            "VALUES (1,'p','2026-05-03','r',?,'5:20/km',15.4,?,'{}')", (goal, HR_MAX),
        )
        for n, start, end in [(1, "2026-04-06", "2026-04-12"), (2, "2026-04-13", "2026-04-19"),
                              (3, "2026-04-20", "2026-04-26"), (4, "2026-04-27", "2026-05-03")]:
            await c.execute(
                "INSERT INTO weeks(id,plan_id,number,start_date,end_date,phase,planned_km) "
                "VALUES (?,1,?,?,?,'Base',40)", (n, n, start, end),
            )
        workouts = [
            (1, 1, 3, "2026-04-08", "tempo", PACE_STRUCT),
            (2, 2, 3, "2026-04-15", "tempo", PACE_STRUCT),
            (3, 2, 5, "2026-04-17", "easy", EASY_STRUCT),
            (4, 2, 6, "2026-04-18", "intervals", PACE_STRUCT),
        ]
        if race:
            workouts.append((5, 4, 7, "2026-05-03", "race", None))
        for wid, week, dow, day, kind, struct in workouts:
            await c.execute(
                "INSERT INTO workouts(id,week_id,day_of_week,date,original_date,kind,distance_km,"
                "description,structure_json) VALUES (?,?,?,?,?,?,?,'x',?)",
                (wid, week, dow, day, day, kind, 42.2 if kind == "race" else 10, struct),
            )
        runs = [
            ("a1", 1, "2026-04-08", laps(275, 168)),
            ("a2", 2, "2026-04-15", laps(268, 166)),
            ("a3", 3, "2026-04-17", laps(300, 170)),   # easy session: not a key one
            ("a4", 4, "2026-04-18", laps(230, 180)),   # intervals: left out
        ]
        for aid, wid, day, splits in runs:
            await c.execute(
                "INSERT INTO activities(id,workout_id,start_time,local_date,type,distance_m,duration_s,"
                "avg_pace_s_per_km,avg_hr,splits_json) VALUES (?,?,?,?,'running',8000,2400,300,160,?)",
                (aid, wid, f"{day}T08:00:00", day, json.dumps(splits)),
            )
        await c.commit()


@pytest.mark.asyncio
async def test_race_estimate_week_by_week(client):
    await _seed()
    data = await est.race_estimate(date(2026, 4, 22))
    assert data["available"] is True
    assert data["distance_km"] == 42.195
    assert data["goal_s"] == 13500
    assert data["sessions"] == 2
    v1 = est.session_vma(laps(275, 168), HR_MAX)
    v2 = est.session_vma(laps(268, 166), HR_MAX)
    assert data["estimate_s"] == est.race_time_s((v1 + v2) / 2, 42.195)
    assert data["previous_s"] == data["estimate_s"]          # nothing new in the last week
    weeks = data["weeks"]
    assert [w["week_number"] for w in weeks] == [1, 2, 3]    # week 4 has not started
    assert weeks[0]["estimate_s"] == est.race_time_s(v1, 42.195)
    assert weeks[1]["estimate_s"] == data["estimate_s"]
    assert weeks[1]["estimate_s"] < weeks[0]["estimate_s"]   # the second session was better
    assert 9000 < data["estimate_s"] < 18000


@pytest.mark.asyncio
async def test_race_estimate_endpoint_without_sessions_or_plan(client):
    r = await client.get("/api/stats/race-estimate")
    assert r.status_code == 200
    assert r.json() == {"available": False}

    await _seed(goal="", race=False)
    async with connect() as c:
        await c.execute("DELETE FROM activities")
        await c.execute("UPDATE plans SET target_pace = ''")
        await c.commit()
    assert (await client.get("/api/stats/race-estimate")).json() == {"available": False}

    async with connect() as c:
        await c.execute("UPDATE plans SET goal_time = '3h45', target_pace = '5:20/km'")
        await c.commit()
    data = (await client.get("/api/stats/race-estimate")).json()
    assert data["available"] is True
    assert data["distance_km"] == 42.195
    assert data["estimate_s"] is None
    assert data["sessions"] == 0
