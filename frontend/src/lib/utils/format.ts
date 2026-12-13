// Locale-aware formatting. Everything takes the UI language so that dates and
// numbers follow the language button, not the browser.
import type { Lang } from "@azrodorza/inkrr";

export const LOCALES: Record<Lang, string> = { fr: "fr-FR", en: "en-GB" };

/** Parses YYYY-MM-DD as a local date (no time zone shift). */
export function parseDay(iso: string): Date {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d);
}

/** Today as YYYY-MM-DD in the device's time zone. */
export function todayIso(now: Date = new Date()): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}

/** Whole days from `a` to `b` (both YYYY-MM-DD). */
export function daysBetween(a: string, b: string): number {
  return Math.round((parseDay(b).getTime() - parseDay(a).getTime()) / 86_400_000);
}

export function formatPaceSeconds(s: number | null | undefined): string {
  if (s == null || s === 0) return "—";
  const total = Math.round(s);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}/km`;
}

export function formatDuration(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  return h > 0 ? `${h}h${String(m).padStart(2, "0")}` : `${m} min`;
}

export type DateVariant = "short" | "long" | "day" | "weekdayDay" | "full";

const DATE_OPTIONS: Record<DateVariant, Intl.DateTimeFormatOptions> = {
  short: { weekday: "short", day: "numeric", month: "short" },
  long: { weekday: "long", day: "numeric", month: "long" },
  day: { day: "numeric", month: "short" },
  weekdayDay: { weekday: "short", day: "numeric" },
  full: { day: "numeric", month: "long", year: "numeric" },
};

export function makeFormatters(lang: Lang) {
  const locale = LOCALES[lang];
  const number = (digits: number) =>
    new Intl.NumberFormat(locale, { maximumFractionDigits: digits });
  const fixed = (digits: number) =>
    new Intl.NumberFormat(locale, { minimumFractionDigits: digits, maximumFractionDigits: digits });

  return {
    locale,
    /** A calendar day given as YYYY-MM-DD (or an ISO datetime, cut to its day). */
    date: (iso: string, variant: DateVariant = "long") =>
      new Intl.DateTimeFormat(locale, DATE_OPTIONS[variant]).format(parseDay(iso)),
    /** A precise instant (ISO datetime), shown in the device's time zone. */
    dateTime: (iso: string) =>
      new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })
        .format(new Date(iso)),
    /** Name of a weekday, 1 = Monday … 7 = Sunday. */
    weekday: (dow: number, width: "narrow" | "short" | "long" = "short") =>
      new Intl.DateTimeFormat(locale, { weekday: width }).format(new Date(2024, 0, dow)), // 1 Jan 2024 is a Monday
    /** A race time: "3h45", "45:30", "1h02:05". */
    raceTime: (seconds: number) => {
      const h = Math.floor(seconds / 3600);
      const m = Math.floor((seconds % 3600) / 60);
      const s = Math.round(seconds % 60);
      const mm = String(m).padStart(2, "0");
      const ss = String(s).padStart(2, "0");
      if (h === 0) return `${m}:${ss}`;
      return s === 0 ? `${h}h${mm}` : `${h}h${mm}:${ss}`;
    },
    num: (n: number, digits = 1) => number(digits).format(n),
    /** Kilometres of a planned session: "12 km", "7.5 km". */
    km: (km: number | null | undefined) => (km == null ? "—" : `${number(1).format(km)} km`),
    /** Kilometres actually run, from metres: "12.34 km". */
    kmFromMeters: (m: number) => `${fixed(2).format(m / 1000)} km`,
    pct: (n: number, digits = 0) => `${fixed(digits).format(n)} %`,
    pace: formatPaceSeconds,
    duration: formatDuration,
  };
}

export type Formatters = ReturnType<typeof makeFormatters>;
