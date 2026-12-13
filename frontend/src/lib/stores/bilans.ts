
import { writable, derived } from "svelte/store";
import { api } from "#lib/api.ts";
import { planStore } from "#lib/stores/plan.ts";
import type { Activity, PullSummary, ReconcileSummary } from "#lib/types.ts";

/**
 * Linking or unlinking a run recomputes the verdict and the session's status
 * server-side: the plan has to be fetched again.
 */
function reloadPlan(): Promise<void> {
  return planStore.load({ force: true });
}

function createBilansStore() {
  const { subscribe, set, update } = writable<Activity[]>([]);

  async function load() {
    const list = await api.listActivities();
    set(list);
  }

  async function manualPull(): Promise<PullSummary> {
    const summary = await api.pullActivities();
    await load();
    if (summary.matched > 0) await reloadPlan();
    return summary;
  }

  async function match(activityId: string, workoutId: number) {
    const updated = await api.matchActivity(activityId, workoutId);
    update((arr) => arr.map((a) => (a.id === activityId ? updated : a)));
    await reloadPlan();
    return updated;
  }

  async function unmatch(activityId: string) {
    const updated = await api.unmatchActivity(activityId);
    update((arr) => arr.map((a) => (a.id === activityId ? updated : a)));
    await reloadPlan();
    return updated;
  }

  /** Runs the automatic matching again on the runs that have no session. */
  async function reconcile(): Promise<ReconcileSummary> {
    const summary = await api.reconcileActivities();
    await load();
    if (summary.matched > 0) await reloadPlan();
    return summary;
  }

  return { subscribe, load, manualPull, match, unmatch, reconcile };
}

export const bilans = createBilansStore();

export const unmatchedBilans = derived(bilans, ($all) =>
  $all.filter((a) => a.workout_id === null),
);

export const matchedBilans = derived(bilans, ($all) =>
  $all.filter((a) => a.workout_id !== null),
);

/** The day of a run, in the runner's time zone when the server gives it. */
export function activityDay(a: Activity): string {
  return a.local_date ?? a.start_time.slice(0, 10);
}
