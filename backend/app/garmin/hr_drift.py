"""HR drift (cardiac drift) from per-km splits, excluding the last 15 %.

Rationale: training plans often end long runs with a "finish strong" kick
(faster last 2-3 km). Including those splits artificially inflates the drift
metric, masking the real aerobic drift signal we want to track.

Definition:
    kept   = splits[: n - ceil(0.15 * n)]
    drift  = avg(second_half(kept)) / avg(first_half(kept)) - 1

Returns None when the kept sub-list doesn't yield at least 2 HR values to
compare, or when the first-half average is zero.
"""
from __future__ import annotations

import math

from app.models.activity import Split

LAST_FRACTION_EXCLUDED = 0.15


def compute_hr_drift(splits: list[Split]) -> float | None:
    hr_values = [s.avg_hr for s in splits if s.avg_hr is not None]
    if len(hr_values) < 2:
        return None

    drop = math.ceil(len(hr_values) * LAST_FRACTION_EXCLUDED)
    kept = hr_values[: len(hr_values) - drop]
    if len(kept) < 2:
        return None

    mid = len(kept) // 2
    first_half = kept[:mid]
    second_half = kept[mid:]
    if not first_half or not second_half:
        return None
    avg_first = sum(first_half) / len(first_half)
    avg_second = sum(second_half) / len(second_half)
    if avg_first == 0:
        return None
    return avg_second / avg_first - 1.0
