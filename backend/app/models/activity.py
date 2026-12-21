"""Activity domain model — Garmin pull + verdict."""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

VerdictLabel = Literal["propre", "à surveiller", "notable"]


class Split(BaseModel):
    km: int
    pace_s_per_km: int
    avg_hr: int | None = None
    # length of the lap; absent on runs imported before it was kept
    duration_s: int | None = None


class Verdict(BaseModel):
    verdict: VerdictLabel
    severity: int = Field(ge=0, le=2)
    messages: list[str] = Field(default_factory=list)


class Activity(BaseModel):
    id: str
    workout_id: int | None = None
    # who linked or unlinked it: 'auto' | 'manual' | None (not decided yet)
    match_source: Literal["auto", "manual"] | None = None
    start_time: datetime
    # the day of the run in the runner's time zone
    local_date: date | None = None
    type: str
    distance_m: int
    duration_s: int
    avg_pace_s_per_km: int
    avg_hr: int | None = None
    max_hr: int | None = None
    avg_cadence_spm: int | None = None
    avg_stride_length_cm: int | None = None
    avg_gct_ms: int | None = None
    avg_vertical_osc_mm: int | None = None
    avg_vertical_ratio: float | None = None
    avg_power_w: int | None = None
    calories: int | None = None
    elevation_gain_m: int | None = None
    training_effect_aerobic: float | None = None
    training_effect_anaerobic: float | None = None
    hr_zones: dict[str, int] = Field(default_factory=dict)
    hr_zones_plan: dict[str, int] = Field(default_factory=dict)
    splits: list[Split] = Field(default_factory=list)
    hr_drift_pct: float | None = None
    verdict: Verdict | None = None
    fetched_at: datetime | None = None
