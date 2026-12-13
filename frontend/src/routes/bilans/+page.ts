import { api } from "#lib/api.ts";
import { bilans } from "#lib/stores/bilans.ts";
import { planStore } from "#lib/stores/plan.ts";

export async function load() {
  planStore.load();
  const [, health] = await Promise.all([bilans.load(), api.health()]);
  return { lastPullAt: health.last_pull_at };
}
