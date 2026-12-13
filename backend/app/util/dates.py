# backend/app/util/dates.py
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo


def compute_week_bounds(race_date: date, total_weeks: int, week_number: int) -> tuple[date, date]:
    """
    Week N starts Monday and ends on the following Sunday.
    Week `total_weeks` ends on race_date (which must be a Sunday).
    """
    if race_date.weekday() != 6:  # Sunday = 6
        raise ValueError(f"race_date {race_date} must be a Sunday")
    if not (1 <= week_number <= total_weeks):
        raise ValueError(f"week_number {week_number} out of range")
    weeks_from_end = total_weeks - week_number
    end = race_date - timedelta(days=weeks_from_end * 7)
    start = end - timedelta(days=6)
    return start, end


def workout_date(week_start: date, day_of_week: int) -> date:
    """day_of_week: 1=Monday .. 7=Sunday."""
    if not (1 <= day_of_week <= 7):
        raise ValueError(f"day_of_week {day_of_week} out of 1..7")
    return week_start + timedelta(days=day_of_week - 1)


def local_date_of(moment: datetime) -> date:
    """The calendar day of `moment` in the runner's time zone (naive = UTC)."""
    from app.settings import settings

    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(ZoneInfo(settings.tz)).date()
