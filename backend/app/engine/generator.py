"""Plan generation: a race, a runner, the days they can run → a full plan.

Pure and deterministic (same request and same `today` give the same plan),
no I/O. The steps:

1. Physiology: VMA (given, or derived from a race result, or from the goal),
   heart-rate zones as shares of HR max, paces per zone as shares of VMA,
   race pace from the goal time.
2. Length and phases: Monday-to-Sunday weeks ending with the race week,
   8 to 30 weeks; base, build, peak, then a taper sized to the distance.
3. Weekly volume: from what the runner runs now up to a peak that depends
   on the distance, at most +10 % a week, a lighter week every fourth,
   then the taper.
4. Sessions: a long run, one or two quality sessions depending on the phase
   and the number of days, easy runs for the rest.
5. Placement: long run on its day, quality sessions away from it and from
   each other.
6. Structure of each session (what is sent to the watch) and its text.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

ENGINE_VERSION = "algo-1.0.0"
MIN_WEEKS = 8
MAX_WEEKS = 30


class PlanError(ValueError):
    """The request cannot make a plan. `code` says why."""

    def __init__(self, code: str, **extra) -> None:
        super().__init__(code)
        self.code = code
        self.extra = extra


@dataclass(frozen=True)
class PlanRequest:
    race_name: str
    race_date: date
    distance_km: float
    goal_time_s: int | None
    vma_kmh: float | None
    pr_distance_km: float | None
    pr_time_s: int | None
    hr_max: int
    weekly_km: float
    run_days: tuple[int, ...]  # 1 = Monday … 7 = Sunday
    long_run_day: int
    lang: str = "fr"


# ── texts ───────────────────────────────────────────────────────────────
_T = {
    "fr": {
        "base": "Base", "build": "Développement", "peak": "Spécifique",
        "taper": "Affûtage", "race": "Course", "deload": "Décharge",
        "rest": "Repos", "easy": "Footing Z2", "recovery": "Footing très souple",
        "long": "Sortie longue Z2", "long_finish": "Sortie longue\n{a} km Z2 +\n{b} km à {pace}/km",
        "warm": "Échauff {km} km", "cool": "Retour calme {km} km",
        "intervals": "{reps}x{dist} m à {pace}/km\nRécup {rec}",
        "tempo": "{reps}x{km} km au seuil ({pace}/km)\nRécup {rec}",
        "tempo_one": "{km} km au seuil ({pace}/km)",
        "specific": "{km} km à allure course ({pace}/km)",
        "strides": "Footing souple\n+ 4 lignes droites", "race_day": "Course : {name}\nAllure cible {pace}/km",
        "total": "{km} km", "sec": "{s} s", "min": "{m} min",
        "note_deload": "Semaine allégée : on assimile.", "note_race": "Semaine de course.",
        "note_taper": "Moins de volume, on garde un peu d'intensité.",
    },
    "en": {
        "base": "Base", "build": "Build", "peak": "Peak",
        "taper": "Taper", "race": "Race", "deload": "Recovery",
        "rest": "Rest", "easy": "Easy run Z2", "recovery": "Very easy run",
        "long": "Long run Z2", "long_finish": "Long run\n{a} km Z2 +\n{b} km at {pace}/km",
        "warm": "Warm-up {km} km", "cool": "Cool-down {km} km",
        "intervals": "{reps}x{dist} m at {pace}/km\nRecovery {rec}",
        "tempo": "{reps}x{km} km at threshold ({pace}/km)\nRecovery {rec}",
        "tempo_one": "{km} km at threshold ({pace}/km)",
        "specific": "{km} km at race pace ({pace}/km)",
        "strides": "Easy run\n+ 4 strides", "race_day": "Race: {name}\nTarget pace {pace}/km",
        "total": "{km} km", "sec": "{s} s", "min": "{m} min",
        "note_deload": "Lighter week: let the work sink in.", "note_race": "Race week.",
        "note_taper": "Less volume, a little intensity kept.",
    },
}


def _km(value: float) -> str:
    return f"{value:g}"


def pace_text(seconds_per_km: float) -> str:
    s = int(round(seconds_per_km))
    return f"{s // 60}:{s % 60:02d}"


def _pace_of(speed_kmh: float) -> float:
    return 3600.0 / speed_kmh


# ── 1. physiology ───────────────────────────────────────────────────────
def _race_fraction(distance_km: float) -> float:
    """Share of VMA a trained runner holds over a distance."""
    points = [(3, 0.97), (5, 0.94), (10, 0.90), (21.1, 0.84), (42.195, 0.78), (100, 0.65)]
    if distance_km <= points[0][0]:
        return points[0][1]
    for (d0, f0), (d1, f1) in zip(points, points[1:], strict=False):
        if distance_km <= d1:
            return f0 + (f1 - f0) * (distance_km - d0) / (d1 - d0)
    return points[-1][1]


def resolve_vma(req: PlanRequest) -> tuple[float, bool]:
    """`(vma_kmh, estimated)`: given, else from the race result, else from the
    goal, else from the weekly volume."""
    if req.vma_kmh:
        return round(req.vma_kmh, 1), False
    if req.pr_distance_km and req.pr_time_s:
        speed = req.pr_distance_km / (req.pr_time_s / 3600)
        return round(speed / _race_fraction(req.pr_distance_km), 1), True
    if req.goal_time_s:
        speed = req.distance_km / (req.goal_time_s / 3600)
        return round(speed / _race_fraction(req.distance_km), 1), True
    return round(min(17.0, 11.5 + req.weekly_km / 20), 1), True


def build_zones(hr_max: int, vma: float) -> dict[str, dict]:
    """Zones in the plan's stored shape: bpm bounds (contiguous) and paces
    `[fast, slow]` per km."""
    b = [0, round(hr_max * 0.60), round(hr_max * 0.75), round(hr_max * 0.85),
         round(hr_max * 0.90), hr_max]
    shares = {"Z2": (0.72, 0.62), "Z3": (0.82, 0.76), "Z4": (0.90, 0.85), "Z5": (1.00, 0.95)}
    zones: dict[str, dict] = {}
    for i in range(5):
        name = f"Z{i + 1}"
        zones[name] = {"bpm": [b[i], b[i + 1]]}
        if name in shares:
            fast, slow = shares[name]
            zones[name]["pace"] = [pace_text(_pace_of(vma * fast)), pace_text(_pace_of(vma * slow))]
    return zones


def race_pace_s(req: PlanRequest, vma: float) -> float:
    if req.goal_time_s:
        return req.goal_time_s / req.distance_km
    # "Just finish": a little under what the VMA allows.
    return _pace_of(vma * _race_fraction(req.distance_km) * 0.95)


# ── 2. length and phases ────────────────────────────────────────────────
def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def week_starts(race_date: date, today: date) -> list[date]:
    if race_date <= today:
        raise PlanError("race_in_past")
    race_monday = _monday(race_date)
    # Starts on the next Monday (today when today is a Monday).
    first = today if today.weekday() == 0 else _monday(today) + timedelta(days=7)
    weeks = (race_monday - first).days // 7 + 1
    if weeks < MIN_WEEKS:
        earliest = first + timedelta(weeks=MIN_WEEKS - 1)
        raise PlanError("race_too_soon", earliest_date=earliest.isoformat())
    weeks = min(weeks, MAX_WEEKS)
    start = race_monday - timedelta(weeks=weeks - 1)
    return [start + timedelta(weeks=i) for i in range(weeks)]


def taper_weeks(distance_km: float) -> int:
    """Weeks of taper, race week included."""
    if distance_km >= 30:
        return 3
    return 2 if distance_km >= 15 else 1


def phase_keys(total: int, distance_km: float) -> list[str]:
    taper = taper_weeks(distance_km)
    work = total - taper
    base = max(2, round(work * 0.40))
    peak = max(1, round(work * 0.25))
    build = work - base - peak
    if build < 1:
        base, build = base - (1 - build), 1
    return ["base"] * base + ["build"] * build + ["peak"] * peak + ["taper"] * (taper - 1) + ["race"]


# ── 3. weekly volume ────────────────────────────────────────────────────
def peak_volume(distance_km: float, weekly_km: float, sessions: int) -> float:
    if distance_km >= 30:
        lo, hi = 40.0, 90.0
    elif distance_km >= 15:
        lo, hi = 30.0, 65.0
    elif distance_km >= 8:
        lo, hi = 25.0, 55.0
    else:
        lo, hi = 20.0, 45.0
    # No more than about 16 km a session on average.
    hi = min(hi, sessions * 16.0)
    return max(lo if lo <= hi else hi, min(hi, weekly_km * 1.6))


def weekly_volumes(keys: list[str], start_km: float, peak_km: float) -> tuple[list[float], list[bool]]:
    """Planned km per week (race excluded for the race week) and the lighter
    weeks. Climbs at most 10 % a week, one week in four is lighter."""
    work = [i for i, k in enumerate(keys) if k in ("base", "build", "peak")]
    volumes = [0.0] * len(keys)
    deload = [False] * len(keys)
    current = max(12.0, min(start_km, peak_km))
    reached = current
    for n, i in enumerate(work):
        last_work_week = n == len(work) - 1
        if n % 4 == 3 and not last_work_week:
            deload[i] = True
            volumes[i] = reached * 0.75
            continue
        if n > 0:
            current = min(peak_km, reached * 1.10)
        volumes[i] = reached = current
    tail = [i for i, k in enumerate(keys) if k in ("taper", "race")]
    factors = {1: [0.40], 2: [0.70, 0.35], 3: [0.75, 0.55, 0.30]}[len(tail)]
    for i, f in zip(tail, factors, strict=True):
        volumes[i] = reached * f
    return [round(v) for v in volumes], deload


# ── 5. placement ────────────────────────────────────────────────────────
def _gap(a: int, b: int) -> int:
    d = abs(a - b) % 7
    return min(d, 7 - d)


def quality_days(run_days: tuple[int, ...], long_day: int, count: int) -> list[int]:
    """Days for the quality sessions: never the long-run day nor the day
    before it, as far from it and from each other as the week allows."""
    day_before = (long_day - 2) % 7 + 1
    free = [d for d in run_days if d not in (long_day, day_before)]
    if not free:
        free = [d for d in run_days if d != long_day]
    chosen: list[int] = []
    for _ in range(count):
        best = None
        for d in free:
            if d in chosen:
                continue
            distance = min([_gap(d, long_day)] + [_gap(d, c) for c in chosen])
            if chosen and distance < 2:
                continue
            if best is None or (distance, -d) > best[0]:
                best = ((distance, -d), d)
        if best is None:
            break
        chosen.append(best[1])
    return chosen


# ── 6. sessions ─────────────────────────────────────────────────────────
def _range(pace_s: float, spread: int = 5) -> dict:
    return {"kind": "pace_range", "min": pace_text(pace_s - spread), "max": pace_text(pace_s + spread)}


def _zone_pace(zones: dict, zone: str) -> dict:
    fast, slow = zones[zone]["pace"]
    return {"kind": "pace_range", "min": fast, "max": slow}


def _step(kind: str, *, m: int | None = None, s: int | None = None, target: dict | None = None) -> dict:
    return {"type": kind, "distance_m": m, "duration_s": s, "target": target, "note": None}


_Z2 = {"kind": "hr_zone", "zone": "Z2"}
_Z1 = {"kind": "hr_zone", "zone": "Z1"}


def _session(kind: str, km: float, description: str, steps: list[dict]) -> dict:
    return {
        "kind": kind,
        "distance_km": km,
        "description": f"{_km(km)} km\n{description}",
        "structure": {
            "kind": kind, "total_distance_km": km, "estimated_duration_s": None, "steps": steps,
        },
    }


def easy_run(km: float, t: dict, *, recovery: bool = False) -> dict:
    return _session("easy", km, t["recovery" if recovery else "easy"],
                    [_step("active", m=int(km * 1000), target=_Z1 if recovery else _Z2)])


def long_run(km: float, t: dict, *, finish_km: float = 0, pace_s: float = 0) -> dict:
    if finish_km >= 2:
        text = t["long_finish"].format(a=_km(km - finish_km), b=_km(finish_km), pace=pace_text(pace_s))
        steps = [
            _step("active", m=int((km - finish_km) * 1000), target=_Z2),
            _step("active", m=int(finish_km * 1000), target=_range(pace_s)),
        ]
        return _session("long_run", km, text.split("\n", 1)[1], steps) | {
            "description": f"{_km(km)} km\n{text}"
        }
    return _session("long_run", km, t["long"], [_step("active", m=int(km * 1000), target=_Z2)])


_INTERVALS = [(400, 75), (800, 120), (1000, 120), (600, 90), (1200, 150), (500, 90)]


def intervals(km: float, variant: int, zones: dict, t: dict) -> dict:
    """VMA work: repeats at Z5 pace with a timed recovery jog."""
    rep_m, rest_s = _INTERVALS[variant % len(_INTERVALS)]
    warm, cool = 2.0, 1.5 if km >= 8 else 1.0
    pace = zones["Z5"]["pace"]
    # recovery jog counted at about 150 m per minute
    per_rep_km = rep_m / 1000 + rest_s / 60 * 0.15
    reps = max(3, min(12 if rep_m <= 500 else 8, round((km - warm - cool) / per_rep_km)))
    total = round(warm + cool + reps * per_rep_km)
    text = "\n".join([
        t["warm"].format(km=_km(warm)),
        t["intervals"].format(reps=reps, dist=rep_m, pace=f"{pace[0]}-{pace[1]}",
                              rec=t["sec"].format(s=rest_s)),
        t["cool"].format(km=_km(cool)),
    ])
    steps = [
        _step("warmup", m=int(warm * 1000), target=_Z2),
        {"type": "interval_set", "reps": reps, "children": [
            _step("active", m=rep_m, target=_zone_pace(zones, "Z5")),
            _step("recovery", s=rest_s, target={"kind": "effort", "label": "souple"}),
        ]},
        _step("cooldown", m=int(cool * 1000), target=_Z2),
    ]
    return _session("intervals", float(max(total, 4)), text, steps)


def tempo(km: float, zones: dict, t: dict) -> dict:
    """Threshold work: one block, or blocks with a short jog, at Z4 pace."""
    warm, cool = 2.0, 1.5
    block = max(2.0, min(10.0, km - warm - cool))
    pace = f"{zones['Z4']['pace'][0]}-{zones['Z4']['pace'][1]}"
    if block >= 5:
        reps = 2 if block < 8 else 3
        each = round(block / reps)
        rest_s = 120
        main_text = t["tempo"].format(reps=reps, km=_km(each), pace=pace, rec=t["min"].format(m=2))
        main = [{"type": "interval_set", "reps": reps, "children": [
            _step("active", m=int(each * 1000), target=_zone_pace(zones, "Z4")),
            _step("recovery", s=rest_s, target={"kind": "effort", "label": "souple"}),
        ]}]
        total = warm + cool + reps * each + reps * 0.3
    else:
        each = round(block)
        main_text = t["tempo_one"].format(km=_km(each), pace=pace)
        main = [_step("active", m=int(each * 1000), target=_zone_pace(zones, "Z4"))]
        total = warm + cool + each
    text = "\n".join([t["warm"].format(km=_km(warm)), main_text, t["cool"].format(km=_km(cool))])
    steps = [_step("warmup", m=int(warm * 1000), target=_Z2), *main,
             _step("cooldown", m=int(cool * 1000), target=_Z2)]
    return _session("tempo", float(round(total)), text, steps)


def race_specific(km: float, pace_s: float, t: dict, *, cap_km: float) -> dict:
    warm, cool = 2.0, 1.0
    block = float(round(max(2.0, min(cap_km, km - warm - cool))))
    text = "\n".join([
        t["warm"].format(km=_km(warm)),
        t["specific"].format(km=_km(block), pace=pace_text(pace_s)),
        t["cool"].format(km=_km(cool)),
    ])
    steps = [
        _step("warmup", m=int(warm * 1000), target=_Z2),
        _step("active", m=int(block * 1000), target=_range(pace_s)),
        _step("cooldown", m=int(cool * 1000), target=_Z2),
    ]
    return _session("race_specific", warm + block + cool, text, steps)


def shakeout(t: dict) -> dict:
    km = 4.0
    return _session("footing_souple", km, t["strides"], [
        _step("active", m=3200, target=_Z2),
        {"type": "interval_set", "reps": 4, "children": [
            _step("active", m=100, target={"kind": "effort", "label": "vite"}),
            _step("recovery", m=100, target={"kind": "effort", "label": "souple"}),
        ]},
    ])


def race_session(req: PlanRequest, pace_s: float, t: dict) -> dict:
    km = round(req.distance_km, 1)
    return {
        "kind": "race",
        "distance_km": km,
        "description": f"{_km(km)} km\n" + t["race_day"].format(name=req.race_name, pace=pace_text(pace_s)),
        "structure": {
            "kind": "race", "total_distance_km": km, "estimated_duration_s": None,
            "steps": [_step("active", m=int(req.distance_km * 1000), target=_range(pace_s))],
        },
    }


def _rest(t: dict) -> dict:
    return {"kind": "rest", "distance_km": None, "description": t["rest"], "structure": None}


def long_run_cap(distance_km: float) -> float:
    if distance_km >= 30:
        return 32.0
    if distance_km >= 15:
        return 22.0
    return 16.0 if distance_km >= 8 else 12.0


def _week_sessions(
    req: PlanRequest, key: str, deload: bool, volume: float, index: int,
    zones: dict, pace_s: float, t: dict, quality_seen: int, progress: float,
) -> tuple[dict[int, dict], int]:
    """The sessions of a training week, by day. Also returns how many
    interval sessions exist so far (their format rotates)."""
    days = req.run_days
    sessions: dict[int, dict] = {}
    n = len(days)
    cap = long_run_cap(req.distance_km)

    # quality sessions for the phase
    if key == "base":
        wanted = ["tempo"] if index >= 1 and n >= 3 else []
    elif key == "build":
        wanted = ["intervals", "tempo"] if n >= 4 else ["intervals" if index % 2 == 0 else "tempo"]
    elif key == "peak":
        wanted = ["race_specific", "intervals"] if n >= 4 else ["race_specific"]
    else:  # taper
        wanted = ["race_specific"]
    if deload:
        wanted = wanted[:1]

    # The long run takes a growing share of the week: about a third at the
    # start, up to what the distance asks for at the top of the plan.
    top_share = 0.50 if req.distance_km >= 30 else 0.40 if req.distance_km >= 15 else 0.34
    if n <= 3:
        top_share += 0.04
    share_long = 0.32 + (top_share - 0.32) * progress
    long_km = float(round(min(cap, max(6.0, volume * share_long))))
    if key == "taper":
        long_km = float(round(min(volume * 0.40, cap * 0.6)))
    finish = 0.0
    if key == "peak" and req.distance_km >= 15 and not deload:
        finish = float(round(long_km * 0.3))
    sessions[req.long_run_day] = long_run(long_km, t, finish_km=finish, pace_s=pace_s)

    share = volume * (0.18 if n >= 5 else 0.22)
    for day, what in zip(quality_days(days, req.long_run_day, len(wanted)), wanted, strict=False):
        if what == "intervals":
            sessions[day] = intervals(max(6.0, min(share, 13.0)), quality_seen, zones, t)
            quality_seen += 1
        elif what == "tempo":
            sessions[day] = tempo(max(6.0, min(share, 14.0)), zones, t)
        else:
            sessions[day] = race_specific(
                max(6.0, min(share, 16.0)), pace_s, t,
                cap_km=min(12.0, max(3.0, req.distance_km * 0.35)),
            )

    left = [d for d in days if d not in sessions]
    if left:
        remaining = volume - sum(s["distance_km"] for s in sessions.values())
        each = float(round(max(4.0, min(remaining / len(left), long_km - 1, 14.0))))
        for d in left:
            # the day after the long run is a recovery jog
            after_long = d == req.long_run_day % 7 + 1
            sessions[d] = easy_run(max(4.0, each - 1) if after_long else each, t, recovery=after_long)
    return sessions, quality_seen


def _race_week(req: PlanRequest, start: date, volume: float, pace_s: float, t: dict) -> dict[int, dict]:
    race_dow = req.race_date.isoweekday()
    sessions: dict[int, dict] = {race_dow: race_session(req, pace_s, t)}
    before = [d for d in req.run_days if d < race_dow]
    if race_dow - 1 >= 1 and (race_dow - 1) in before:
        sessions[race_dow - 1] = shakeout(t)
        before.remove(race_dow - 1)
    # nothing two days before; short easy runs earlier in the week
    before = [d for d in before if d <= race_dow - 3][:2]
    for i, d in enumerate(before):
        km = float(round(max(4.0, min(8.0, volume / 3))))
        if i == 0 and len(before) == 2:
            sessions[d] = race_specific(km + 1, pace_s, t, cap_km=3.0)
        else:
            sessions[d] = easy_run(km, t)
    return sessions


def generate(req: PlanRequest, today: date) -> dict:
    """The whole plan as plain data (see the module docstring)."""
    days = tuple(sorted(set(req.run_days)))
    if not 3 <= len(days) <= 6 or req.long_run_day not in days or any(d < 1 or d > 7 for d in days):
        raise PlanError("bad_days")
    req = PlanRequest(**{**req.__dict__, "run_days": days})
    t = _T.get(req.lang, _T["fr"])

    vma, estimated = resolve_vma(req)
    zones = build_zones(req.hr_max, vma)
    pace_s = race_pace_s(req, vma)

    starts = week_starts(req.race_date, today)
    keys = phase_keys(len(starts), req.distance_km)
    peak_km = peak_volume(req.distance_km, req.weekly_km, len(days))
    volumes, deloads = weekly_volumes(keys, req.weekly_km or 15.0, peak_km)

    weeks: list[dict] = []
    work_weeks = sum(1 for k in keys if k in ("base", "build", "peak"))
    quality_seen = 0
    index_in_phase: dict[str, int] = {}
    for number, (start, key) in enumerate(zip(starts, keys, strict=True), start=1):
        i = index_in_phase.get(key, 0)
        index_in_phase[key] = i + 1
        deload = deloads[number - 1]
        if key == "race":
            by_day = _race_week(req, start, volumes[number - 1], pace_s, t)
            note = t["note_race"]
        else:
            by_day, quality_seen = _week_sessions(
                req, key, deload, volumes[number - 1], i, zones, pace_s, t, quality_seen,
                progress=min(1.0, (number - 1) / max(1, work_weeks - 1)),
            )
            note = t["note_deload"] if deload else t["note_taper"] if key == "taper" else None
        workouts = []
        for dow in range(1, 8):
            session = by_day.get(dow) or _rest(t)
            workouts.append({
                "day_of_week": dow,
                "date": (start + timedelta(days=dow - 1)).isoformat(),
                **session,
            })
        weeks.append({
            "number": number,
            "start_date": start.isoformat(),
            "end_date": (start + timedelta(days=6)).isoformat(),
            "phase": t["deload"] if deload else t[key],
            "phase_key": key,
            "deload": deload,
            "planned_km": round(sum(w["distance_km"] or 0 for w in workouts), 1),
            "notes": note,
            "workouts": workouts,
        })

    return {
        "engine_version": ENGINE_VERSION,
        "race_name": req.race_name,
        "start_date": starts[0].isoformat(),
        "race_date": req.race_date.isoformat(),
        "total_weeks": len(weeks),
        "goal_time_s": req.goal_time_s,
        "target_pace": pace_text(pace_s),
        "vma_kmh": vma,
        "vma_estimated": estimated,
        "hr_max": req.hr_max,
        "zones": zones,
        "peak_km": max(w["planned_km"] for w in weeks if w["phase_key"] != "race"),
        "total_km": round(sum(w["planned_km"] for w in weeks), 1),
        "sessions": sum(1 for w in weeks for s in w["workouts"] if s["kind"] != "rest"),
        "weeks": weeks,
    }
