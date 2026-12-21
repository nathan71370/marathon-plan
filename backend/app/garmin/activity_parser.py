"""Garmin raw API dicts → Activity domain model.

Pure function — no I/O. Source of truth for field mapping:
- `summaryDTO` fields on `Garmin.get_activity(id)` response (NOT `get_activity_details`,
  which returns metric time-series without a summaryDTO — see adapter.py)
- `lapDTOs` on `get_activity_splits(id)` response
- Zone list on `get_activity_hr_in_timezones(id)` response

Garmin returns heterogeneous payloads — missing fields, null values, and
occasional string-where-int are routine. Every field is parsed through a
null-safe coercer.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timezone
from typing import Any

from app.models.activity import Activity, Split
from app.util.dates import local_date_of

_CM_PER_M = 100
_M_PER_KM = 1000.0


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _start_time_utc(raw: str | None, *, now: Callable[[], datetime] = _now_utc) -> datetime:
    """Parse Garmin's `startTimeGMT` (no timezone, treat as UTC).

    Falls back to `now()` when Garmin returns an empty/malformed timestamp —
    `now` is injectable so tests can pin the fallback without wall-clock drift.
    """
    if not raw:
        return now()
    # Garmin returns "2026-04-17T07:00:00.0" or "2026-04-17 07:00:00"
    raw = raw.replace(" ", "T").rstrip("Z").split(".")[0]
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return now()
    return dt.replace(tzinfo=timezone.utc)


def _local_date(raw: str | None, start_utc: datetime) -> date:
    """The day of the run where it was run: Garmin's `startTimeLocal` when it
    is there, else the UTC start seen from the configured time zone."""
    if raw:
        try:
            return date.fromisoformat(raw.replace(" ", "T")[:10])
        except ValueError:
            pass
    return local_date_of(start_utc)


def _pace_s_per_km(distance_m: float, duration_s: float) -> int:
    if not distance_m:
        return 0
    return int(round(duration_s / (distance_m / _M_PER_KM)))


def _int_or_none(v: Any) -> int | None:
    if v is None:
        return None
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return None


def _float_or_none(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _parse_splits(splits_raw: dict) -> list[Split]:
    laps = splits_raw.get("lapDTOs") or []
    out: list[Split] = []
    for i, lap in enumerate(laps, start=1):
        dist = _float_or_none(lap.get("distance")) or 0.0
        dur = _float_or_none(lap.get("duration")) or 0.0
        out.append(Split(
            km=i,
            pace_s_per_km=_pace_s_per_km(dist, dur),
            avg_hr=_int_or_none(lap.get("averageHR")),
            duration_s=round(dur) if dur > 0 else None,
        ))
    return out


def _parse_hr_zones(zones_raw: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for z in zones_raw or []:
        n = _int_or_none(z.get("zoneNumber"))
        secs = _int_or_none(z.get("secsInZone"))
        if n is None or secs is None:
            continue
        out[f"z{n}"] = secs
    return out


def parse_activity(
    *,
    activity_id: str,
    detail: dict,
    splits: dict,
    hr_zones: list[dict],
) -> Activity:
    detail = detail or {}
    splits = splits or {}
    hr_zones = hr_zones or []
    summary = detail.get("summaryDTO") or {}
    atype = (detail.get("activityTypeDTO") or {}).get("typeKey") or "running"

    distance_m = int(round(_float_or_none(summary.get("distance")) or 0.0))
    duration_s = int(round(_float_or_none(summary.get("duration")) or 0.0))
    stride_m = _float_or_none(summary.get("averageStrideLength"))

    start_time = _start_time_utc(summary.get("startTimeGMT"))

    return Activity(
        id=activity_id,
        workout_id=None,
        start_time=start_time,
        local_date=_local_date(summary.get("startTimeLocal"), start_time),
        type=atype,
        distance_m=distance_m,
        duration_s=duration_s,
        avg_pace_s_per_km=_pace_s_per_km(distance_m, duration_s),
        avg_hr=_int_or_none(summary.get("averageHR")),
        max_hr=_int_or_none(summary.get("maxHR")),
        avg_cadence_spm=_int_or_none(summary.get("averageRunCadence")),
        avg_stride_length_cm=(
            int(round(stride_m * _CM_PER_M)) if stride_m is not None else None
        ),
        avg_gct_ms=_int_or_none(summary.get("avgGroundContactTime")),
        avg_vertical_osc_mm=_int_or_none(summary.get("avgVerticalOscillation")),
        avg_vertical_ratio=_float_or_none(summary.get("avgVerticalRatio")),
        avg_power_w=_int_or_none(summary.get("averagePower")),
        calories=_int_or_none(summary.get("calories")),
        elevation_gain_m=_int_or_none(summary.get("elevationGain")),
        training_effect_aerobic=_float_or_none(summary.get("trainingEffect")),
        training_effect_anaerobic=_float_or_none(summary.get("anaerobicTrainingEffect")),
        hr_zones=_parse_hr_zones(hr_zones),
        splits=_parse_splits(splits),
    )
