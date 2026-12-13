import { writable } from "svelte/store";
import { api } from "#lib/api.ts";
import type { WeeklyStat, StatsTrends, PhaseLoad } from "#lib/types.ts";

type StatsState = {
  weekly: WeeklyStat[];
  trends: StatsTrends | null;
  byPhase: PhaseLoad[];
  loaded: boolean;
};

const initial: StatsState = {
  weekly: [],
  trends: null,
  byPhase: [],
  loaded: false,
};

const internal = writable(initial);

export const stats = {
  subscribe: internal.subscribe,
  /** Each part is loaded on its own: without a plan some answer 404. */
  async loadAll() {
    const [weekly, trends, byPhase] = await Promise.all([
      api.getStatsWeekly(8).catch(() => []),
      api.getStatsTrends().catch(() => null),
      api.getStatsByPhase().catch(() => []),
    ]);
    internal.set({ weekly, trends, byPhase, loaded: true });
  },
};
