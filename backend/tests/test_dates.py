# backend/tests/test_dates.py
from datetime import date
from app.util.dates import compute_week_bounds, workout_date


def test_week_25_ends_on_race_day():
    start, end = compute_week_bounds(date(2026, 10, 4), 25, 25)
    assert end == date(2026, 10, 4)
    assert start == date(2026, 9, 28)


def test_week_1_is_correct():
    start, end = compute_week_bounds(date(2026, 10, 4), 25, 1)
    assert start == date(2026, 4, 13)
    assert end == date(2026, 4, 19)


def test_rejects_non_sunday_race_date():
    import pytest
    with pytest.raises(ValueError):
        compute_week_bounds(date(2026, 10, 5), 25, 1)  # Monday


def test_workout_date_thursday_of_week_1():
    d = workout_date(date(2026, 4, 13), 4)  # Thursday = day 4
    assert d == date(2026, 4, 16)
