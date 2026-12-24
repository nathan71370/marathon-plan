// Tune-up races: the choices of the form.
import { HALF_KM } from "#lib/splits.ts";

export type TuneUpChoice = "10k" | "half" | "other";

export const TUNEUP_DISTANCES: { id: Exclude<TuneUpChoice, "other">; km: number }[] = [
  { id: "10k", km: 10 },
  { id: "half", km: 21.1 },
];

/** Days the goal race keeps for itself: no other race in its last two weeks. */
export const DAYS_BEFORE_GOAL = 14;

/** Distance in km of a choice; `null` while "other" has no figure. */
export function tuneUpKm(choice: TuneUpChoice, customKm: number | null): number | null {
  if (choice === "other") return customKm != null && Number.isFinite(customKm) ? Math.round(customKm * 10) / 10 : null;
  return TUNEUP_DISTANCES.find((d) => d.id === choice)?.km ?? null;
}

/** Last day (ISO) a tune-up race can be run before a goal race. */
export function lastTuneUpDay(raceDate: string): string {
  const [y, m, d] = raceDate.split("-").map(Number);
  const day = new Date(Date.UTC(y, m - 1, d - DAYS_BEFORE_GOAL));
  return day.toISOString().slice(0, 10);
}

/** "10 km", "half" or the distance: how a result is named. */
export function isHalf(km: number): boolean {
  return Math.abs(km - HALF_KM) < 0.06;
}
