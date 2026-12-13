import { writable } from "svelte/store";
import { api, errorCode } from "#lib/api.ts";
import { cacheGet, cacheSet } from "#lib/utils/idb.ts";
import type { TodayData } from "#lib/types.ts";

/** The plan exists but today is outside it (not started yet, or over). */
export const NO_WEEK = "no_week_for_today";
/** Codes that are an answer, not a failure: there is simply nothing today. */
const NOTHING_TODAY = ["plan_not_seeded", NO_WEEK];

type TodayState = {
  data: TodayData | null;
  loading: boolean;
  error: string | null;
  /** Error code of the last failure ("plan_not_seeded", "no_week_for_today"…). */
  code: string | null;
  stale: boolean;
};

function createTodayStore() {
  const { subscribe, set, update } = writable<TodayState>(
    { data: null, loading: false, error: null, code: null, stale: false },
  );

  async function load() {
    // Keep what is on screen while reloading (no blank flash after an edit).
    let current: TodayData | null = null;
    update((s) => {
      current = s.data;
      return { ...s, loading: true, error: null, code: null };
    });
    const cached = current ?? (await cacheGet<TodayData>("today"));
    if (!current && cached) set({ data: cached, loading: true, error: null, code: null, stale: true });
    try {
      const data = await api.getToday();
      await cacheSet("today", data);
      set({ data, loading: false, error: null, code: null, stale: false });
    } catch (e) {
      const code = errorCode(e);
      if (code && NOTHING_TODAY.includes(code)) {
        // Yesterday's cached "today" would be wrong: drop it.
        await cacheSet("today", null);
        set({ data: null, loading: false, error: (e as Error).message, code, stale: false });
        return;
      }
      set({
        data: cached,
        loading: false,
        error: (e as Error).message,
        code,
        stale: !!cached,
      });
    }
  }

  return { subscribe, load };
}
export const todayStore = createTodayStore();
