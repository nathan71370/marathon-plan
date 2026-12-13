import pytest

from app.garmin.hr_drift import compute_hr_drift
from app.models.activity import Split


def _splits(hrs: list[int | None]) -> list[Split]:
    return [Split(km=i + 1, pace_s_per_km=360, avg_hr=h) for i, h in enumerate(hrs)]


def test_drift_flat_returns_zero():
    splits = _splits([150, 150, 150, 150, 150, 150])
    assert compute_hr_drift(splits) == pytest.approx(0.0, abs=1e-6)


def test_drift_positive():
    # 6 splits, drop ceil(0.15*6)=1 -> kept=[138,140,142,150,154]
    # mid=2, first=[138,140]=139, second=[142,150,154]=148.67
    # drift = 148.67/139 - 1 ≈ 0.0695
    splits = _splits([138, 140, 142, 150, 154, 158])
    assert compute_hr_drift(splits) == pytest.approx(0.0695, abs=0.005)


def test_drift_negative_returns_value():
    # 6 splits, drop 1 -> kept=[155,155,155,140,140]
    # mid=2, first=[155,155]=155, second=[155,140,140]=145
    # drift = 145/155 - 1 ≈ -0.0645
    splits = _splits([155, 155, 155, 140, 140, 140])
    assert compute_hr_drift(splits) == pytest.approx(-0.0645, abs=0.005)


def test_drift_returns_none_on_too_few_splits():
    assert compute_hr_drift(_splits([150])) is None
    assert compute_hr_drift([]) is None


def test_drift_ignores_missing_hr():
    splits = [
        Split(km=1, pace_s_per_km=360, avg_hr=140),
        Split(km=2, pace_s_per_km=360, avg_hr=None),
        Split(km=3, pace_s_per_km=360, avg_hr=150),
        Split(km=4, pace_s_per_km=360, avg_hr=160),
    ]
    # after filtering None: [140, 150, 160] (3 values)
    # drop ceil(0.15*3)=1 -> kept=[140, 150], mid=1, first=[140], second=[150]
    # drift = 150/140 - 1 ≈ 0.0714
    assert compute_hr_drift(splits) == pytest.approx(0.0714, abs=0.005)


def test_drift_all_null_returns_none():
    splits = _splits([None, None, None, None])
    assert compute_hr_drift(splits) is None


def test_drift_first_half_zero_returns_none():
    # HR=0 is physiologically impossible but passes the `is not None` filter;
    # the avg_first==0 guard returns None rather than dividing by zero.
    # 4 values, drop ceil(0.15*4)=1 -> kept=[0,0,150], mid=1
    # first=[0]=0 -> avg_first==0 -> None
    splits = _splits([0, 0, 150, 150])
    assert compute_hr_drift(splits) is None


def test_drift_excludes_last_15_percent_of_splits():
    # 20 splits — last 15 % = 3 splits (ceil(20 * 0.15) = 3) excluded.
    # First 17 kept splits: [140]*17 flat → drift = 0.
    # If the last 3 [170,175,180] were included, drift would be positive.
    hrs = [140] * 17 + [170, 175, 180]
    splits = _splits(hrs)
    assert compute_hr_drift(splits) == pytest.approx(0.0, abs=1e-6)


def test_drift_preserves_short_run_behavior():
    # 6 splits [138,140,142,150,154,158], drop ceil(0.15*6)=1
    # kept = [138,140,142,150,154] → first=[138,140], second=[142,150,154]
    # drift = 148.67/139 - 1 ≈ 0.0695
    splits = _splits([138, 140, 142, 150, 154, 158])
    result = compute_hr_drift(splits)
    assert result is not None
    assert result == pytest.approx(0.0695, abs=0.005)


def test_drift_under_2_kept_splits_returns_none():
    # 2 splits → drop ceil(0.15*2)=1 → 1 kept → not enough to halve → None
    splits = _splits([150, 160])
    assert compute_hr_drift(splits) is None
