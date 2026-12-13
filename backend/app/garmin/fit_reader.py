"""Parse a raw FIT blob → list of (elapsed_seconds, hr_bpm) samples.

Pure read-only — no I/O. Tolerant of malformed input: returns `[]` rather than
raising, so callers can fall back silently to Garmin's pre-bucketed zones.
"""
from __future__ import annotations

import io

import fitdecode


def extract_hr_samples(fit_blob: bytes) -> list[tuple[int, int]]:
    """Return `[(elapsed_s, hr_bpm), ...]` from FIT record messages.

    Samples without a heart_rate field are skipped. Elapsed seconds are
    normalised so the first kept sample is t=0.
    """
    if not fit_blob:
        return []
    out: list[tuple[int, int]] = []
    t0: int | None = None
    try:
        with fitdecode.FitReader(io.BytesIO(fit_blob)) as reader:
            for frame in reader:
                if not isinstance(frame, fitdecode.FitDataMessage):
                    continue
                if frame.name != "record":
                    continue
                hr = _field(frame, "heart_rate")
                ts = _field(frame, "timestamp")
                if hr is None or ts is None:
                    continue
                ts_s = int(ts.timestamp()) if hasattr(ts, "timestamp") else int(ts)
                if t0 is None:
                    t0 = ts_s
                out.append((ts_s - t0, int(hr)))
    except (fitdecode.FitError, ValueError, OSError):
        return []
    return out


def _field(frame, name: str):
    try:
        return frame.get_value(name)
    except KeyError:
        return None
