from datetime import date, timedelta

import pytest

from app.engine.generator import (
    PlanError, PlanRequest, generate, phase_keys, quality_days, resolve_vma, week_starts,
)
from app.models.workout_structure import WorkoutStructure

TODAY = date(2026, 12, 13)  # a Sunday


def request(**changes) -> PlanRequest:
    base = dict(
        race_name="Marathon de Paris", race_date=date(2027, 4, 11), distance_km=42.195,
        goal_time_s=3 * 3600 + 40 * 60, vma_kmh=15.5, pr_distance_km=None, pr_time_s=None,
        hr_max=190, weekly_km=35, run_days=(1, 2, 4, 6, 7), long_run_day=7, lang="en",
    )
    base.update(changes)
    return PlanRequest(**base)


CASES = [
    request(),
    request(run_days=(2, 4, 6), long_run_day=6, weekly_km=15),
    request(distance_km=21.1, goal_time_s=None, vma_kmh=None, race_date=date(2027, 3, 14)),
    request(distance_km=10, goal_time_s=50 * 60, race_date=date(2027, 2, 13), run_days=(1, 3, 5, 6)
            , long_run_day=6),
    request(distance_km=5, goal_time_s=None, vma_kmh=None, pr_distance_km=10, pr_time_s=3000,
            race_date=date(2027, 2, 10), run_days=(1, 2, 3, 4, 5, 6), long_run_day=6, weekly_km=0),
    request(race_date=date(2028, 4, 9)),  # far away
]


@pytest.mark.parametrize("req", CASES)
def test_every_plan_is_well_formed(req):
    plan = generate(req, TODAY)
    weeks = plan["weeks"]
    assert 8 <= len(weeks) <= 30 and plan["total_weeks"] == len(weeks)
    assert [w["number"] for w in weeks] == list(range(1, len(weeks) + 1))
    assert weeks[-1]["phase_key"] == "race"
    for previous, week in zip(weeks, weeks[1:], strict=False):
        assert date.fromisoformat(week["start_date"]) - date.fromisoformat(previous["start_date"]) \
            == timedelta(days=7)
    races = 0
    for week in weeks:
        assert date.fromisoformat(week["start_date"]).weekday() == 0
        assert len(week["workouts"]) == 7
        for i, w in enumerate(week["workouts"], start=1):
            assert w["day_of_week"] == i
            if w["kind"] == "rest":
                assert w["structure"] is None and w["distance_km"] is None
                continue
            assert w["distance_km"] > 0 and w["description"]
            WorkoutStructure.model_validate(w["structure"])
            if w["kind"] == "race":
                races += 1
                assert w["date"] == req.race_date.isoformat()
            elif week["phase_key"] != "race":
                assert i in req.run_days
        # nothing after the race
    assert races == 1
    last = weeks[-1]["workouts"]
    assert all(w["kind"] == "rest" for w in last if w["date"] > req.race_date.isoformat())


@pytest.mark.parametrize("req", CASES)
def test_volume_climbs_gently_and_tapers(req):
    plan = generate(req, TODAY)
    work = [w for w in plan["weeks"] if w["phase_key"] in ("base", "build", "peak")]
    top = 0.0
    for week in work:
        if top and not week["deload"]:
            # rounding of sessions leaves a little slack over the 10 %
            assert week["planned_km"] <= top * 1.10 + 4
        top = max(top, week["planned_km"])
    taper = [w for w in plan["weeks"] if w["phase_key"] == "taper"]
    assert all(w["planned_km"] < top for w in taper)


@pytest.mark.parametrize("req", CASES)
def test_hard_sessions_are_kept_apart(req):
    hard = {"intervals", "tempo", "race_specific"}
    for week in generate(req, TODAY)["weeks"][:-1]:
        kinds = {w["day_of_week"]: w["kind"] for w in week["workouts"]}
        before_long = (req.long_run_day - 2) % 7 + 1
        free = [d for d in req.run_days if d not in (req.long_run_day, before_long)]
        if free:
            assert kinds[before_long] not in hard
        assert kinds[req.long_run_day] == "long_run"


def test_marathon_long_run_reaches_marathon_lengths():
    plan = generate(request(weekly_km=45), TODAY)
    longest = max(w["distance_km"] for wk in plan["weeks"] for w in wk["workouts"]
                  if w["kind"] == "long_run")
    assert 26 <= longest <= 32


def test_same_request_same_plan():
    assert generate(request(), TODAY) == generate(request(), TODAY)


def test_goal_gives_the_race_pace():
    plan = generate(request(distance_km=10, goal_time_s=3000, race_date=date(2027, 3, 7)), TODAY)
    assert plan["target_pace"] == "5:00"
    assert plan["vma_estimated"] is False


def test_vma_comes_from_a_race_result_when_not_given():
    vma, estimated = resolve_vma(request(vma_kmh=None, pr_distance_km=10, pr_time_s=3000))
    assert estimated and 13.0 <= vma <= 13.7  # 12 km/h held at about 90 %


def test_zones_are_contiguous_and_follow_hr_max():
    zones = generate(request(), TODAY)["zones"]
    assert zones["Z5"]["bpm"][1] == 190
    for a, b in zip("12345", "2345", strict=False):
        assert zones[f"Z{a}"]["bpm"][1] == zones[f"Z{b}"]["bpm"][0]


def test_race_too_soon_names_the_first_possible_date():
    with pytest.raises(PlanError) as e:
        generate(request(race_date=TODAY + timedelta(days=30)), TODAY)
    assert e.value.code == "race_too_soon"
    earliest = date.fromisoformat(e.value.extra["earliest_date"])
    assert len(week_starts(earliest, TODAY)) == 8


def test_race_in_the_past():
    with pytest.raises(PlanError) as e:
        generate(request(race_date=TODAY), TODAY)
    assert e.value.code == "race_in_past"


@pytest.mark.parametrize("days,long_day", [((1, 2), 2), ((1, 3, 5), 7), ((1, 2, 3, 4, 5, 6, 7), 7)])
def test_bad_days(days, long_day):
    with pytest.raises(PlanError) as e:
        generate(request(run_days=days, long_run_day=long_day), TODAY)
    assert e.value.code == "bad_days"


def test_far_race_starts_thirty_weeks_before():
    plan = generate(request(race_date=date(2028, 4, 9)), TODAY)
    assert plan["total_weeks"] == 30
    assert plan["start_date"] == "2027-09-13"


def test_midweek_race_has_a_shakeout_the_day_before():
    plan = generate(request(distance_km=10, race_date=date(2027, 3, 6),  # a Saturday
                            run_days=(2, 4, 5, 7), long_run_day=7), TODAY)
    last = {w["day_of_week"]: w["kind"] for w in plan["weeks"][-1]["workouts"]}
    assert last[6] == "race" and last[5] == "footing_souple" and last[7] == "rest"


def test_phases_always_in_order():
    for total in range(8, 31):
        for distance in (5, 10, 21.1, 42.195):
            keys = phase_keys(total, distance)
            assert len(keys) == total
            order = ["base", "build", "peak", "taper", "race"]
            assert keys == sorted(keys, key=order.index)
            assert {"base", "build", "peak", "race"} <= set(keys)


def test_quality_days_avoid_the_long_run():
    assert quality_days((1, 2, 4, 6, 7), 7, 2) == [4, 2] or set(quality_days((1, 2, 4, 6, 7), 7, 2)) == {2, 4}
    assert 6 not in quality_days((1, 2, 4, 6, 7), 7, 2)
