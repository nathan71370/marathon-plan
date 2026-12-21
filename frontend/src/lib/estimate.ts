// What the plan screen says about the estimated race time.

/** A gap between two race times, rounded to 10 s: what the estimate is worth. */
export function gapParts(seconds: number): { min: number; s: number } {
  const rounded = Math.round(Math.abs(seconds) / 10) * 10;
  return { min: Math.floor(rounded / 60), s: rounded % 60 };
}

/** -1 faster than the reference, 1 slower, 0 within 10 seconds of it. */
export function side(estimate: number, reference: number): -1 | 0 | 1 {
  const gap = estimate - reference;
  return Math.abs(gap) < 10 ? 0 : gap < 0 ? -1 : 1;
}

/** The weekly figures that exist, oldest first. */
export function series(weeks: { week_number: number; estimate_s: number | null }[]): number[] {
  return weeks.flatMap((w) => (w.estimate_s == null ? [] : [w.estimate_s]));
}
