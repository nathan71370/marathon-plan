# backend/app/models/api.py
from pydantic import BaseModel
from .domain import Plan, Week, Workout

class WeekWithWorkouts(Week):
    workouts: list[Workout]

class FullPlanResponse(BaseModel):
    plan: Plan
    weeks: list[WeekWithWorkouts]
    stats: dict  # {total_km_planned, total_km_done, days_to_race}

class TodayResponse(BaseModel):
    today: Workout | None
    week: Week
    next_workout: Workout | None
    km_this_week: float
    km_planned_this_week: float
    days_to_race: int
