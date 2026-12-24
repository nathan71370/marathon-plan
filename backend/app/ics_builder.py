"""Build iCalendar (RFC 5545) feed from plan + weeks + workouts."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Iterable

from app.models.domain import Plan, Week, Workout


KIND_LABELS = {
    "easy": "Easy",
    "intervals": "Intervals",
    "tempo": "Tempo",
    "long_run": "Long Run",
    "race_specific": "Spécifique marathon",
    "footing_souple": "Footing souple",
    "race": "Marathon",
    "tuneup_race": "Course de préparation",
}


def _escape_ics(text: str) -> str:
    """Escape per RFC 5545: backslash, comma, semicolon, newline."""
    return (
        text.replace("\\", "\\\\")
            .replace("\n", "\\n")
            .replace(",", "\\,")
            .replace(";", "\\;")
    )


def _now_utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _event_summary(w: Workout) -> str:
    label = KIND_LABELS.get(w.kind, w.kind.title())
    if w.distance_km:
        return f"{label} · {w.distance_km:g} km"
    return label


def _event_description(w: Workout) -> str:
    parts = [w.description]
    if w.structure and w.structure.steps:
        parts.append("")
        for step in w.structure.steps:
            if step.type == "interval_set":
                parts.append(f"  {step.reps}× (structured)")
            else:
                target = ""
                if step.target:
                    if step.target.kind == "pace":
                        target = f" @ {step.target.value}/km"
                    elif step.target.kind == "pace_range":
                        target = f" @ {step.target.min}–{step.target.max}/km"
                    elif step.target.kind == "hr_zone":
                        target = f" · {step.target.zone}"
                if step.distance_m:
                    amount = (f"{step.distance_m/1000:g} km"
                              if step.distance_m >= 1000 else f"{step.distance_m} m")
                else:
                    amount = f"{step.duration_s}s"
                parts.append(f"  {step.type}: {amount}{target}")
    return _escape_ics("\n".join(parts))


def build_calendar(
    plan: Plan,
    weeks_with_workouts: list[tuple[Week, list[Workout]]],
    time_hhmm: str,
    tz: str,
) -> str:
    """Assemble the full iCalendar text.

    Events are placed at `time_hhmm` local (e.g. "17:30") on their date.
    Duration comes from `workout.structure.estimated_duration_s` (default 1h if missing).
    """
    hh, mm = [int(x) for x in time_hhmm.split(":")]
    now = _now_utc_stamp()
    lines: list[str] = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//marathon-plan//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:Marathon · {plan.name}",
        f"X-WR-TIMEZONE:{tz}",
        "REFRESH-INTERVAL;VALUE=DURATION:PT1H",
        "X-PUBLISHED-TTL:PT1H",
    ]

    for _week, workouts in weeks_with_workouts:
        for w in workouts:
            if w.kind == "rest":
                continue
            start = datetime.combine(w.date, datetime.min.time()).replace(hour=hh, minute=mm)
            duration_s = (w.structure.estimated_duration_s
                          if w.structure and w.structure.estimated_duration_s else 3600)
            end = start + timedelta(seconds=duration_s)
            lines.extend([
                "BEGIN:VEVENT",
                f"UID:workout-{w.id}@marathon-plan.local",
                f"DTSTAMP:{now}",
                f"DTSTART;TZID={tz}:{start.strftime('%Y%m%dT%H%M%S')}",
                f"DTEND;TZID={tz}:{end.strftime('%Y%m%dT%H%M%S')}",
                f"SUMMARY:{_escape_ics(_event_summary(w))}",
                f"DESCRIPTION:{_event_description(w)}",
                "CATEGORIES:Marathon Training",
                "END:VEVENT",
            ])

    lines.append("END:VCALENDAR")
    # CRLF per RFC 5545, final newline
    return "\r\n".join(lines) + "\r\n"
