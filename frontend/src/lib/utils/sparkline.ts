/**
 * Pure helpers to draw inline SVG sparklines — no library.
 *
 * - `normalize` maps numbers to 0..1 (inverse = 1-x for "lower is better" metrics).
 * - `sparklinePath` returns an SVG `d` attribute string for a polyline that
 *   fits `width × height` and is drawn with y=0 at the top. Callers pick
 *   stroke/fill and wrap in <svg>.
 */

export function normalize(values: number[]): number[] {
  if (values.length === 0) return [];
  const min = Math.min(...values);
  const max = Math.max(...values);
  if (max === min) return values.map(() => 0.5);
  return values.map((v) => (v - min) / (max - min));
}

export function sparklinePath(
  values: number[],
  width: number,
  height: number,
  opts: { invert?: boolean } = {},
): string {
  if (values.length < 2) return "";
  const normed = normalize(values).map((v) => (opts.invert ? 1 - v : v));
  const step = width / (values.length - 1);
  const parts: string[] = [];
  for (let i = 0; i < normed.length; i++) {
    const x = Math.round(i * step * 100) / 100;
    const y = Math.round((1 - normed[i]) * height * 100) / 100;
    parts.push(`${i === 0 ? "M" : "L"}${x},${y}`);
  }
  return parts.join(" ");
}
