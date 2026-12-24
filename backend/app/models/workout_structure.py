# backend/app/models/workout_structure.py
from __future__ import annotations
from typing import Literal, Union, Annotated
from pydantic import BaseModel, Field, model_validator

Kind = Literal["easy", "intervals", "tempo", "long_run", "race_specific", "footing_souple", "race", "tuneup_race"]
StepType = Literal["warmup", "active", "recovery", "cooldown"]
Zone = Literal["Z1", "Z2", "Z3", "Z4", "Z5"]

class PaceTarget(BaseModel):
    kind: Literal["pace"]
    value: str  # "4:18"

class PaceRangeTarget(BaseModel):
    kind: Literal["pace_range"]
    min: str
    max: str

class HrRangeTarget(BaseModel):
    kind: Literal["hr_range"]
    min: int
    max: int

class HrZoneTarget(BaseModel):
    kind: Literal["hr_zone"]
    zone: Zone

class EffortTarget(BaseModel):
    kind: Literal["effort"]
    label: Literal["easy", "souple", "vite"]

Target = Annotated[
    Union[PaceTarget, PaceRangeTarget, HrRangeTarget, HrZoneTarget, EffortTarget],
    Field(discriminator="kind"),
]

class SimpleStep(BaseModel):
    type: StepType
    distance_m: int | None = None
    duration_s: int | None = None
    target: Target | None = None
    note: str | None = None

    @model_validator(mode="after")
    def check_xor_distance_duration(self) -> "SimpleStep":
        has_d, has_t = self.distance_m is not None, self.duration_s is not None
        if has_d == has_t:
            raise ValueError("SimpleStep requires exactly one of distance_m or duration_s")
        return self

class RepeatStep(BaseModel):
    type: Literal["interval_set"]
    reps: int = Field(ge=1, le=50)
    children: list[SimpleStep]

Step = Union[SimpleStep, RepeatStep]

class WorkoutStructure(BaseModel):
    kind: Kind
    total_distance_km: float
    estimated_duration_s: int | None = None
    steps: list[Step]
