// The "create a plan" wizard: its form state, validation and conversion to
// the API's PlanRequest. Pure functions, kept out of the page so they can be
// tested.
import type { PlanDefaults, PlanRequest } from "#lib/types.ts";
import { parseDay, todayIso } from "#lib/utils/format.ts";

export type DistanceChoice = "5k" | "10k" | "half" | "marathon" | "other";

export const DISTANCES: Record<Exclude<DistanceChoice, "other">, number> = {
  "5k": 5,
  "10k": 10,
  half: 21.1,
  marathon: 42.195,
};

/** The server refuses a race less than 8 weeks away. */
export const MIN_WEEKS = 8;
export const STEPS = 4;

export type WizardForm = {
  raceName: string;
  raceDate: string;
  distance: DistanceChoice;
  customKm: number | null;
  goal: "finish" | "time";
  goalTimeS: number | null;
  weeklyKm: number | null;
  hrMax: number | null;
  vmaKmh: number | null;
  /** Distance of a recent race result; null = none given. */
  prDistance: Exclude<DistanceChoice, "other"> | null;
  prTimeS: number | null;
  runDays: number[];
  longRunDay: number | null;
};

export function emptyForm(): WizardForm {
  return {
    raceName: "",
    raceDate: "",
    distance: "marathon",
    customKm: null,
    goal: "time",
    goalTimeS: null,
    weeklyKm: null,
    hrMax: null,
    vmaKmh: null,
    prDistance: null,
    prTimeS: null,
    runDays: [2, 4, 6, 7],
    longRunDay: 7,
  };
}

/** Fills what the runner has not typed yet with what the server knows. */
export function withDefaults(form: WizardForm, d: PlanDefaults): WizardForm {
  const runDays = d.run_days && d.run_days.length >= 3 ? [...d.run_days].sort() : form.runDays;
  const longRunDay = d.long_run_day && runDays.includes(d.long_run_day) ? d.long_run_day : form.longRunDay;
  return {
    ...form,
    hrMax: form.hrMax ?? d.hr_max,
    vmaKmh: form.vmaKmh ?? d.vma_kmh,
    weeklyKm: form.weeklyKm ?? (d.weekly_km == null ? null : Math.round(d.weekly_km)),
    runDays,
    longRunDay: longRunDay && runDays.includes(longRunDay) ? longRunDay : runDays[runDays.length - 1],
  };
}

export function distanceKm(form: WizardForm): number | null {
  return form.distance === "other" ? form.customKm : DISTANCES[form.distance];
}

/** Earliest race date the server accepts, as YYYY-MM-DD. */
export function earliestRaceDate(today: string = todayIso()): string {
  const d = parseDay(today);
  d.setDate(d.getDate() + MIN_WEEKS * 7);
  return todayIso(d);
}

/** Seconds per km of the goal, or null when it cannot be computed. */
export function goalPaceS(form: WizardForm): number | null {
  const km = distanceKm(form);
  if (form.goal !== "time" || !form.goalTimeS || !km || km <= 0) return null;
  return form.goalTimeS / km;
}

export function splitTime(seconds: number | null): { h: number; m: number; s: number } | null {
  if (seconds == null) return null;
  return { h: Math.floor(seconds / 3600), m: Math.floor((seconds % 3600) / 60), s: Math.round(seconds % 60) };
}

/** Keys of `wizard.errors` in the dictionary. */
export type WizardError =
  | "name" | "date" | "dateSoon" | "customKm" | "goalTime"
  | "weeklyKm" | "hrMax" | "vma" | "prTime"
  | "daysCount" | "longRunDay";

export type FieldErrors = Partial<Record<string, WizardError>>;

const between = (v: number | null, min: number, max: number) => v != null && Number.isFinite(v) && v >= min && v <= max;

/** What is wrong on one step (1 to 3); an empty object means "continue". */
export function stepErrors(step: number, f: WizardForm, today: string = todayIso()): FieldErrors {
  const e: FieldErrors = {};
  if (step === 1) {
    const name = f.raceName.trim();
    if (name.length < 1 || name.length > 80) e.raceName = "name";
    if (!/^\d{4}-\d{2}-\d{2}$/.test(f.raceDate)) e.raceDate = "date";
    else if (f.raceDate < earliestRaceDate(today)) e.raceDate = "dateSoon";
    if (f.distance === "other" && !between(f.customKm, 3, 100)) e.customKm = "customKm";
    if (f.goal === "time" && !(f.goalTimeS && f.goalTimeS > 0)) e.goalTime = "goalTime";
  } else if (step === 2) {
    if (!between(f.weeklyKm, 0, 200)) e.weeklyKm = "weeklyKm";
    if (!between(f.hrMax, 120, 230)) e.hrMax = "hrMax";
    if (f.vmaKmh != null && !between(f.vmaKmh, 5, 30)) e.vmaKmh = "vma";
    if (f.prDistance && !(f.prTimeS && f.prTimeS > 0)) e.prTime = "prTime";
  } else if (step === 3) {
    if (f.runDays.length < 3 || f.runDays.length > 6) e.runDays = "daysCount";
    else if (f.longRunDay == null || !f.runDays.includes(f.longRunDay)) e.longRunDay = "longRunDay";
  }
  return e;
}

/** First step that still has an error, or null when the form is complete. */
export function firstInvalidStep(f: WizardForm, today: string = todayIso()): number | null {
  for (let step = 1; step < STEPS; step++) {
    if (Object.keys(stepErrors(step, f, today)).length > 0) return step;
  }
  return null;
}

/** Call only on a form without errors. */
export function toRequest(f: WizardForm, lang: "fr" | "en"): PlanRequest {
  return {
    race_name: f.raceName.trim(),
    race_date: f.raceDate,
    distance_km: distanceKm(f) ?? DISTANCES.marathon,
    goal_time_s: f.goal === "time" ? f.goalTimeS : null,
    vma_kmh: f.vmaKmh,
    pr: f.prDistance && f.prTimeS ? { distance_km: DISTANCES[f.prDistance], time_s: f.prTimeS } : null,
    hr_max: f.hrMax ?? 0,
    weekly_km: f.weeklyKm ?? 0,
    run_days: [...f.runDays].sort((a, b) => a - b),
    long_run_day: f.longRunDay ?? f.runDays[f.runDays.length - 1],
    lang,
  };
}

/** Adds or removes a running day, keeping the long run on a chosen day. */
export function toggleDay(f: WizardForm, day: number): WizardForm {
  const runDays = f.runDays.includes(day)
    ? f.runDays.filter((d) => d !== day)
    : [...f.runDays, day].sort((a, b) => a - b);
  const longRunDay = f.longRunDay != null && runDays.includes(f.longRunDay)
    ? f.longRunDay
    : runDays.length > 0 ? runDays[runDays.length - 1] : null;
  return { ...f, runDays, longRunDay };
}

// ---- kept across a reload (sessionStorage) ----

const KEY = "marathon-new-plan";

type Saved = { step: number; form: WizardForm };

export function loadSaved(): Saved | null {
  try {
    const raw = sessionStorage.getItem(KEY);
    if (!raw) return null;
    const saved = JSON.parse(raw) as Saved;
    if (!saved || typeof saved.step !== "number" || typeof saved.form !== "object") return null;
    return { step: Math.min(STEPS, Math.max(1, saved.step)), form: { ...emptyForm(), ...saved.form } };
  } catch {
    return null;
  }
}

export function save(step: number, form: WizardForm): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify({ step, form }));
  } catch {
    // Private browsing: the wizard still works, a reload just starts over.
  }
}

export function clearSaved(): void {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    // nothing to clear
  }
}
