
import { writable, get } from "svelte/store";
import { api, errorCode } from "#lib/api.ts";
import { cacheGet, cacheSet } from "#lib/utils/idb.ts";
import type { FullPlan } from "#lib/types.ts";

type PlanState = {
  data: FullPlan | null;
  loading: boolean;
  error: string | null;
  /** Error code of the last failure; "plan_not_seeded" means there is no plan yet. */
  code: string | null;
  stale: boolean;
};

/** Error code the API answers with when no plan has been created yet. */
export const NO_PLAN = "plan_not_seeded";

const store = writable<PlanState>({
  data: null,
  loading: false,
  error: null,
  code: null,
  stale: false,
});

/**
 * Load the plan.
 *
 * Default is a best-effort fetch that SHORT-CIRCUITS if data is already
 * in memory — this way SvelteKit's hover-preload on navigation links
 * (which runs each target route's load() speculatively) doesn't cause
 * network storms or UI flash on the currently displayed page.
 *
 * Call `planStore.load({ force: true })` after any mutation that changes
 * the plan server-side (swap, status patch, reset) to actually re-fetch.
 */
async function load(opts: { force?: boolean } = {}): Promise<void> {
  const current = get(store);
  if (current.data && !opts.force) {
    return;
  }

  // Show cached data immediately while the real fetch is in flight.
  if (!current.data) {
    const cached = await cacheGet<FullPlan>("plan");
    if (cached) {
      store.set({ data: cached, loading: true, error: null, code: null, stale: true });
    } else {
      store.set({ data: null, loading: true, error: null, code: null, stale: false });
    }
  } else {
    // Force path: keep current data visible, just flip loading.
    store.update((s) => ({ ...s, loading: true, error: null, code: null }));
  }

  try {
    const data = await api.getPlan();
    await cacheSet("plan", data);
    store.set({ data, loading: false, error: null, code: null, stale: false });
  } catch (e) {
    const code = errorCode(e);
    if (code === NO_PLAN) {
      // The server has no plan: a cached copy would be a lie.
      await cacheSet("plan", null);
      store.set({ data: null, loading: false, error: (e as Error).message, code, stale: false });
      return;
    }
    store.update((s) => ({
      ...s,
      loading: false,
      error: (e as Error).message,
      code,
    }));
  }
}

export const planStore = { subscribe: store.subscribe, load };
