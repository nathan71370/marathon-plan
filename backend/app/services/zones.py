"""Bucket HR samples into plan-defined zones.

Zones arrive as `{z1: {bpm: [low, high]}, ...}` — the same shape stored in
`plans.zones_json`. Bounds are inclusive on both ends; when bounds overlap
(e.g. z2.high == z3.low), the LOWER-numbered zone wins (sample belongs to
whichever zone matched first, scanning z1→z5).

Duration per sample is the gap to the next sample's timestamp. The final
sample is weighted 1s (convention: we don't know when logging ended).
"""
from __future__ import annotations

ZONE_ORDER = ("z1", "z2", "z3", "z4", "z5")


def bucket_hr_samples(
    samples: list[tuple[int, int]],
    zones: dict[str, dict],
) -> dict[str, int]:
    out: dict[str, int] = {z: 0 for z in ZONE_ORDER}
    if not samples:
        return out

    bounds = [_bounds(zones, z) for z in ZONE_ORDER]

    for i, (ts, hr) in enumerate(samples):
        dur = samples[i + 1][0] - ts if i + 1 < len(samples) else 1
        if dur <= 0:
            dur = 1
        zone = _classify(hr, bounds)
        out[zone] += dur
    return out


def _bounds(zones: dict[str, dict], key: str) -> tuple[int, int]:
    spec = zones.get(key) or zones.get(key.upper()) or {}
    bpm = spec.get("bpm") or [0, 0]
    return int(bpm[0]), int(bpm[1])


def _classify(hr: int, bounds: list[tuple[int, int]]) -> str:
    for i, (lo, hi) in enumerate(bounds):
        if lo <= hr <= hi:
            return ZONE_ORDER[i]
    # Out-of-range: below lowest low → z1; above highest high → z5.
    if hr < bounds[0][0]:
        return "z1"
    return "z5"
