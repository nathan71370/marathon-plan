// Race-day split times: what the clock should read at each mark when the goal
// is run at an even pace.
import type { FullPlan } from "#lib/types.ts";

export const MARATHON_KM = 42.195;
export const HALF_KM = 21.0975;

/** Official distances a rounded figure ("42.2 km") stands for. */
const OFFICIAL = [MARATHON_KM, HALF_KM];

export type SplitKind = "km" | "half" | "finish" | "fuel";
/** `fuel` marks a row where something is taken; a "fuel" row exists only for that. */
export type Split = { km: number; seconds: number; kind: SplitKind; fuel?: true };

/** A fuelling rhythm: "a gel every 40 min" or "every 7 km". */
export type Fuel = { every: number; unit: "min" | "km" };
export const FUEL_DEFAULT: Record<Fuel["unit"], number> = { min: 40, km: 7 };
export const FUEL_RANGE: Record<Fuel["unit"], [number, number]> = { min: [10, 120], km: [2, 30] };

/** Seconds of a race time as stored or typed: "3:45:00", "3h45", "3h45:30", "45:30". */
export function parseRaceTime(text: string | null | undefined): number | null {
  const s = (text ?? "").trim().toLowerCase();
  if (!s) return null;
  let m = /^(\d{1,2})\s*h\s*(\d{1,2})?(?:[:'m\s]+(\d{1,2}))?/.exec(s);
  if (m) return total(Number(m[1]), Number(m[2] ?? 0), Number(m[3] ?? 0));
  m = /^(\d{1,3}):(\d{2})(?::(\d{2}))?$/.exec(s);
  if (!m) return null;
  if (m[3] != null) return total(Number(m[1]), Number(m[2]), Number(m[3]));
  // Two parts: "3:45" is hours and minutes, "45:30" minutes and seconds.
  return Number(m[1]) < 10 ? total(Number(m[1]), Number(m[2]), 0) : total(0, Number(m[1]), Number(m[2]));
}

function total(h: number, m: number, s: number): number | null {
  const t = h * 3600 + m * 60 + s;
  return t > 0 ? t : null;
}

/** Seconds per kilometre of a pace: "5:20", "5:20/km", "5'20". */
export function parsePace(text: string | null | undefined): number | null {
  const m = /(\d{1,2})[:'](\d{2})/.exec(text ?? "");
  if (!m) return null;
  const t = Number(m[1]) * 60 + Number(m[2]);
  return t > 0 ? t : null;
}

/** 42.2 → 42.195, 21.1 → 21.0975; anything else is kept. */
export function officialDistance(km: number): number {
  return OFFICIAL.find((d) => Math.abs(d - km) < 0.06) ?? km;
}

/** "3:45:00", "45:30": the clock as a watch shows it. */
export function clock(seconds: number): string {
  const t = Math.round(seconds);
  const h = Math.floor(t / 3600);
  const mm = String(Math.floor((t % 3600) / 60)).padStart(2, "0");
  const ss = String(t % 60).padStart(2, "0");
  return h > 0 ? `${h}:${mm}:${ss}` : `${Number(mm)}:${ss}`;
}

export type RaceGoal = { distanceKm: number; seconds: number };

/**
 * The race of a plan: its distance and goal time. The distance is the one of
 * the race session; a plan without one (imported) gives it through its goal
 * time and pace. `null` when the plan has no goal to split.
 */
export function raceGoal(data: FullPlan): RaceGoal | null {
  const goal = parseRaceTime(data.plan.goal_time);
  const pace = parsePace(data.plan.target_pace);
  const race = data.weeks.flatMap((w) => w.workouts).findLast((w) => w.kind === "race" && w.distance_km);
  let distanceKm = race?.distance_km ? officialDistance(race.distance_km) : null;
  if (distanceKm == null && goal && pace) distanceKm = officialDistance(Math.round((goal / pace) * 10) / 10);
  if (distanceKm == null) return null;
  const seconds = goal ?? (pace ? pace * distanceKm : null);
  return seconds ? { distanceKm, seconds } : null;
}

/**
 * Split times every `step` kilometres at an even pace, with the halfway mark
 * of a marathon and the finish line.
 */
export function splits(distanceKm: number, seconds: number, step: number): Split[] {
  if (!(distanceKm > 0) || !(seconds > 0) || !(step > 0)) return [];
  const pace = seconds / distanceKm;
  const rows: Split[] = [];
  for (let km = step; km < distanceKm - 1e-6; km += step) rows.push({ km, seconds: km * pace, kind: "km" });
  if (Math.abs(distanceKm - MARATHON_KM) < 1e-6) rows.push({ km: HALF_KM, seconds: seconds / 2, kind: "half" });
  rows.sort((a, b) => a.km - b.km);
  rows.push({ km: distanceKm, seconds, kind: "finish" });
  return rows;
}

/** A typed rhythm kept within sensible bounds; `null` when it is not a number. */
export function cleanFuel(every: unknown, unit: unknown): Fuel | null {
  if (unit !== "min" && unit !== "km") return null;
  const n = Math.round(Number(every));
  const [min, max] = FUEL_RANGE[unit];
  return Number.isFinite(n) && n >= min && n <= max ? { every: n, unit } : null;
}

/**
 * The split rows with the fuelling points of a rhythm: a point that falls on
 * a row marks it, the others get a row of their own. Nothing is taken on the
 * finish line.
 */
export function withFuel(rows: Split[], distanceKm: number, seconds: number, fuel: Fuel | null): Split[] {
  if (!fuel || !(fuel.every > 0) || !(distanceKm > 0) || !(seconds > 0)) return rows;
  const pace = seconds / distanceKm;
  const stepKm = fuel.unit === "km" ? fuel.every : (fuel.every * 60) / pace;
  const out = rows.map((r) => ({ ...r }));
  for (let i = 1; i * stepKm < distanceKm - 0.05; i++) {
    const km = i * stepKm;
    // Shown with one decimal: closer than that is the same mark.
    const same = out.find((r) => r.kind !== "finish" && Math.abs(r.km - km) < 0.05);
    if (same) same.fuel = true;
    else out.push({ km, seconds: km * pace, kind: "fuel", fuel: true });
  }
  return out.sort((a, b) => a.km - b.km);
}

/**
 * How many columns a list of `count` rows needs to fit a screen without
 * scrolling, and the type size that goes with it.
 */
export function fitColumns(count: number, width: number, height: number): { cols: number; perCol: number; font: number } {
  let best = { cols: 1, perCol: Math.max(1, count), font: 0 };
  for (let cols = 1; cols <= 6; cols++) {
    const perCol = Math.max(1, Math.ceil(count / cols));
    // A row holds "42 3:45:00": about 7.5 characters of width per unit of type size.
    const font = Math.min((height / perCol) * 0.62, width / cols / 7.5);
    if (font > best.font) best = { cols, perCol, font };
  }
  return { ...best, font: Math.floor(best.font) };
}
