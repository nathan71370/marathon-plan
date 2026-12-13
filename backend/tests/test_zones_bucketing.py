from app.services.zones import bucket_hr_samples

ZONES = {
    "z1": {"bpm": [0, 119]},
    "z2": {"bpm": [119, 149]},
    "z3": {"bpm": [149, 169]},
    "z4": {"bpm": [169, 184]},
    "z5": {"bpm": [184, 199]},
}


def test_bucket_empty_samples():
    assert bucket_hr_samples([], ZONES) == {"z1": 0, "z2": 0, "z3": 0, "z4": 0, "z5": 0}


def test_bucket_single_zone():
    samples = [(i, 130) for i in range(10)]
    out = bucket_hr_samples(samples, ZONES)
    assert out["z2"] == 10
    assert out["z1"] == out["z3"] == out["z4"] == out["z5"] == 0


def test_bucket_mixed_zones():
    samples = [(i, hr) for i, hr in enumerate([100, 100, 130, 130, 160, 180, 190])]
    out = bucket_hr_samples(samples, ZONES)
    assert out["z1"] == 2
    assert out["z2"] == 2
    assert out["z3"] == 1
    assert out["z4"] == 1
    assert out["z5"] == 1


def test_bucket_boundary_upper_inclusive_lower():
    # A sample at 149 should go in Z2 (lower-numbered zone wins on ties)
    samples = [(0, 149)]
    out = bucket_hr_samples(samples, ZONES)
    assert out["z2"] == 1
    assert out["z3"] == 0


def test_bucket_above_max_clamped_to_z5():
    samples = [(0, 205)]
    out = bucket_hr_samples(samples, ZONES)
    assert out["z5"] == 1


def test_bucket_below_min_clamped_to_z1():
    samples = [(0, 50)]
    out = bucket_hr_samples(samples, ZONES)
    assert out["z1"] == 1


def test_bucket_gap_fills_with_last_interval():
    # Samples at t=0,1,2 then t=10. The gap t=2→t=10 keeps hr[2] for 8s.
    # Last sample weighted 1s by convention.
    samples = [(0, 120), (1, 120), (2, 160), (10, 180)]
    out = bucket_hr_samples(samples, ZONES)
    # t=0→1: 1s @ 120 (z2)
    # t=1→2: 1s @ 120 (z2)
    # t=2→10: 8s @ 160 (z3)
    # t=10:   1s @ 180 (z4)
    assert out["z2"] == 2
    assert out["z3"] == 8
    assert out["z4"] == 1
