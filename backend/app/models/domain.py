# backend/app/models/domain.py
from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel
from .workout_structure import WorkoutStructure

WorkoutStatus = Literal["planned", "done", "skipped", "partial"]
Phase = str  # free-form from Excel (may include emoji prefixes)

class Plan(BaseModel):
    id: int
    name: str
    race_date: date
    race_name: str
    goal_time: str
    target_pace: str
    vma_kmh: float
    hr_max: int
    zones_json: dict
    created_at: datetime

class Week(BaseModel):
    id: int
    plan_id: int
    number: int
    start_date: date
    end_date: date
    phase: Phase
    planned_km: float
    notes: str | None = None

class Workout(BaseModel):
    id: int
    week_id: int
    day_of_week: int
    date: date
    original_date: date
    kind: str
    distance_km: float | None = None
    description: str
    structure: WorkoutStructure | None = None
    status: WorkoutStatus
    modified_at: datetime
