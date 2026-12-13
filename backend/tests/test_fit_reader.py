from pathlib import Path

import pytest

from app.garmin.fit_reader import extract_hr_samples

FIXTURE = Path(__file__).parent / "fixtures" / "tiny.fit"


def test_extract_hr_samples_returns_tuples():
    blob = FIXTURE.read_bytes()
    samples = extract_hr_samples(blob)
    assert len(samples) == 10
    for s in samples:
        assert isinstance(s, tuple)
        assert len(s) == 2
        assert isinstance(s[0], int)
        assert isinstance(s[1], int)


def test_extract_hr_samples_values():
    blob = FIXTURE.read_bytes()
    samples = extract_hr_samples(blob)
    hrs = [hr for _, hr in samples]
    assert hrs == [120, 125, 130, 135, 140, 145, 150, 155, 160, 165]


def test_extract_hr_samples_elapsed_starts_at_zero():
    blob = FIXTURE.read_bytes()
    samples = extract_hr_samples(blob)
    assert samples[0][0] == 0
    assert samples[-1][0] == 9


def test_extract_hr_samples_empty_blob():
    assert extract_hr_samples(b"") == []


def test_extract_hr_samples_malformed():
    assert extract_hr_samples(b"not a fit file at all") == []
