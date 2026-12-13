// The latest plan recalculation proposal. A recalculation runs server-side
// for 1 to 3 minutes: while it is "running" the store polls every 2 seconds,
// whether or not the sheet is open.
import { get, writable } from "svelte/store";
import { api, ApiError } from "#lib/api.ts";
import { planStore } from "#lib/stores/plan.ts";
import { todayStore } from "#lib/stores/today.ts";
import type { Proposal } from "#lib/types.ts";

const POLL_MS = 2000;

type ProposalState = {
  proposal: Proposal | null;
  loaded: boolean;
};

const store = writable<ProposalState>({ proposal: null, loaded: false });
let timer: ReturnType<typeof setTimeout> | null = null;

function set(proposal: Proposal | null) {
  store.set({ proposal, loaded: true });
  if (proposal?.status === "running") schedulePoll();
  else stopPolling();
}

function stopPolling() {
  if (timer) clearTimeout(timer);
  timer = null;
}

function schedulePoll() {
  if (timer) return;
  timer = setTimeout(async () => {
    timer = null;
    try {
      set(await api.getProposal());
    } catch {
      // Network blip: keep what we have and try again.
      if (get(store).proposal?.status === "running") schedulePoll();
    }
  }, POLL_MS);
}

/** Reloads everything that shows planned sessions. */
async function reloadPlan() {
  await Promise.all([planStore.load({ force: true }), todayStore.load()]);
}

export const proposalStore = {
  subscribe: store.subscribe,

  /** Fetches the latest proposal (pending, ready, applied…). Never throws. */
  async load(): Promise<void> {
    try {
      set(await api.getProposal());
    } catch (e) {
      // A backend without the feature answers 404: same as "no proposal".
      if (e instanceof ApiError && e.status === 404) set(null);
      else store.update((s) => ({ ...s, loaded: true }));
    }
  },

  /** Starts a recalculation. Throws ApiError (no_key, already_running…). */
  async start(note: string | null, lang: "fr" | "en"): Promise<void> {
    set(await api.recalculatePlan(note, lang));
  },

  /** Applies the ticked changes. Throws ApiError (stale, not_ready). */
  async apply(id: number, workoutIds?: number[]): Promise<Proposal> {
    const applied = await api.applyProposal(id, workoutIds);
    set(applied);
    await reloadPlan();
    return applied;
  },

  /** Undoes an applied proposal. */
  async revert(id: number): Promise<void> {
    set(await api.revertProposal(id));
    await reloadPlan();
  },

  /** Discards a ready or failed proposal. */
  async discard(id: number): Promise<void> {
    await api.discardProposal(id);
    await this.load();
  },
};
