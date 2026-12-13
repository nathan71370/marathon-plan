from datetime import date, datetime, timezone

from app.garmin.matcher import assign, match_workout, status_for
from app.models.activity import Activity
from app.models.domain import Workout


def _activity(d: date, distance_m: int) -> Activity:
    return Activity(
        id=f"A-{d.isoformat()}",
        start_time=datetime.combine(d, datetime.min.time(), tzinfo=timezone.utc),
        type="running",
        distance_m=distance_m,
        duration_s=max(1, distance_m // 3),  # dummy, ~3 m/s
        avg_pace_s_per_km=360,
    )


def _w(id_: int, d: date, kind: str, distance_km: float | None) -> Workout:
    return Workout(
        id=id_,
        week_id=1,
        day_of_week=((d.weekday() + 1) % 7) or 7,
        date=d,
        original_date=d,
        kind=kind,
        distance_km=distance_km,
        description="test",
        status="planned",
        modified_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def test_exact_date_match_preferred_over_neighbor():
    a = _activity(date(2026, 4, 17), 10000)
    cands = [
        _w(1, date(2026, 4, 16), "easy", 10.0),     # ± 1 day
        _w(2, date(2026, 4, 17), "easy", 10.0),     # same day — should win
    ]
    assert match_workout(a, cands) == 2


def test_same_day_accepts_a_run_cut_short_but_not_a_different_run():
    # 6 km of a planned 10 km: still that day's session
    a = _activity(date(2026, 4, 17), 6000)
    assert match_workout(a, [_w(1, date(2026, 4, 17), "easy", 10.0)]) == 1
    # 3 km of a planned 10 km, or 17 km: something else
    assert match_workout(
        _activity(date(2026, 4, 17), 3000), [_w(1, date(2026, 4, 17), "easy", 10.0)]
    ) is None
    assert match_workout(
        _activity(date(2026, 4, 17), 17000), [_w(1, date(2026, 4, 17), "easy", 10.0)]
    ) is None


def test_adjacent_day_needs_a_close_distance():
    a = _activity(date(2026, 4, 17), 11500)
    # planned 10 km the day before → 15 % off → accepted
    assert match_workout(a, [_w(1, date(2026, 4, 16), "easy", 10.0)]) == 1
    # planned 9 km the day before → 27.8 % off → rejected
    assert match_workout(a, [_w(1, date(2026, 4, 16), "easy", 9.0)]) is None


def test_local_day_wins_over_utc_day():
    """A run at 00:30 local time on the 18th is 22:30 UTC on the 17th."""
    a = Activity(
        id="late", start_time=datetime(2026, 4, 17, 22, 30, tzinfo=timezone.utc),
        local_date=date(2026, 4, 18), type="running", distance_m=5000,
        duration_s=1800, avg_pace_s_per_km=360,
    )
    cands = [
        _w(1, date(2026, 4, 17), "easy", 5.2),
        _w(2, date(2026, 4, 18), "easy", 8.0),
    ]
    assert match_workout(a, cands) == 2


def test_assign_is_one_to_one_and_respects_taken_sessions():
    morning = _activity(date(2026, 4, 17), 10000)
    evening = Activity(
        id="evening", start_time=datetime(2026, 4, 17, 17, 0, tzinfo=timezone.utc),
        type="running", distance_m=9000, duration_s=3000, avg_pace_s_per_km=333,
    )
    workouts = [
        _w(1, date(2026, 4, 17), "easy", 10.0),
        _w(2, date(2026, 4, 18), "easy", 9.0),
    ]
    pairs = assign([morning, evening], workouts)
    # the better fit takes the same-day session, the other the next day's
    assert pairs == {morning.id: 1, "evening": 2}
    # a session that already has its run is not offered again
    assert assign([morning], workouts[:1], taken_workout_ids=[1]) == {}


def test_status_for():
    w = _w(1, date(2026, 4, 17), "easy", 10.0)
    assert status_for(_activity(date(2026, 4, 17), 9000), w) == "done"
    assert status_for(_activity(date(2026, 4, 17), 7000), w) == "partial"


def test_exactly_20_percent_delta_matches():
    a = _activity(date(2026, 4, 17), 12000)    # 20% over 10km
    assert match_workout(a, [_w(1, date(2026, 4, 17), "easy", 10.0)]) == 1


def test_rest_candidates_skipped():
    a = _activity(date(2026, 4, 17), 10000)
    assert match_workout(a, [_w(1, date(2026, 4, 17), "rest", None)]) is None


def test_distance_none_skipped():
    a = _activity(date(2026, 4, 17), 10000)
    assert match_workout(
        a, [_w(1, date(2026, 4, 17), "race_specific", None)]
    ) is None


def test_distance_zero_skipped():
    a = _activity(date(2026, 4, 17), 10000)
    assert match_workout(
        a, [_w(1, date(2026, 4, 17), "race_specific", 0.0)]
    ) is None


def test_no_candidates_returns_none():
    a = _activity(date(2026, 4, 17), 10000)
    assert match_workout(a, []) is None


def test_window_strictly_plus_minus_one_day():
    a = _activity(date(2026, 4, 17), 10000)
    assert match_workout(a, [_w(1, date(2026, 4, 15), "easy", 10.0)]) is None
    assert match_workout(a, [_w(1, date(2026, 4, 19), "easy", 10.0)]) is None
    assert match_workout(a, [_w(1, date(2026, 4, 16), "easy", 10.0)]) == 1
    assert match_workout(a, [_w(1, date(2026, 4, 18), "easy", 10.0)]) == 1


def test_neighbor_tiebreak_is_deterministic_by_smaller_time_delta():
    """When no exact-date match, the candidate with the smaller |delta_days|
    wins regardless of input order."""
    a = _activity(date(2026, 4, 17), 10000)
    cands_a = [
        _w(1, date(2026, 4, 18), "easy", 10.0),   # +1 day
        _w(2, date(2026, 4, 16), "easy", 10.0),   # -1 day
    ]
    cands_b = list(reversed(cands_a))
    # Both candidates are ±1 day so time-delta ties; final tiebreak is smallest id → 1
    assert match_workout(a, cands_a) == 1
    assert match_workout(a, cands_b) == 1


def test_exact_date_tiebreak_prefers_smaller_distance_delta_then_smaller_id():
    a = _activity(date(2026, 4, 17), 10000)   # activity = 10 km
    cands = [
        _w(5, date(2026, 4, 17), "easy", 11.0),   # delta 9.1%
        _w(3, date(2026, 4, 17), "easy", 10.5),   # delta 4.76% → closer, should win
        _w(7, date(2026, 4, 17), "easy", 10.5),   # same distance-delta as id=3; id tiebreak → 3 wins
    ]
    assert match_workout(a, cands) == 3
