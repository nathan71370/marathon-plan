<!-- Pick the planned session a run belongs to. -->
<script lang="ts">
  import { fmt, kindLabel, t } from "#lib/i18n/index.ts";
  import { activityDay } from "#lib/stores/bilans.ts";
  import { parseDay } from "#lib/utils/format.ts";
  import Sheet from "./Sheet.svelte";
  import StatusTag from "./StatusTag.svelte";
  import type { Activity, Workout, WeekWithWorkouts } from "#lib/types.ts";

  /** Two-way bound open state. */
  export let open = false;
  /** The run being linked. Null when the sheet is not in use. */
  export let activity: Activity | null = null;
  /** All weeks with their sessions (from the plan store). */
  export let weeks: WeekWithWorkouts[] = [];
  /** Called with the chosen session id. */
  export let onPick: (workoutId: number) => void | Promise<void> = () => {};

  let busy = false;

  /** Up to 8 sessions with a distance, closest in time first. */
  $: candidates = ((): Workout[] => {
    if (!activity) return [];
    const target = parseDay(activityDay(activity)).getTime();
    return weeks
      .flatMap((w) => w.workouts)
      .filter((w) => w.kind !== "rest" && w.distance_km !== null)
      .map((w) => ({ w, delta: Math.abs(parseDay(w.date).getTime() - target) }))
      .sort((a, b) => a.delta - b.delta)
      .slice(0, 8)
      .map((x) => x.w);
  })();

  async function pick(w: Workout) {
    busy = true;
    try {
      await onPick(w.id);
      open = false;
    } finally {
      busy = false;
    }
  }
</script>

<Sheet bind:open title={$t.bilans.matchTitle}
       subtitle={activity ? `${$fmt.date(activityDay(activity), "long")} · ${$fmt.kmFromMeters(activity.distance_m)}` : ""}>
  {#if candidates.length === 0}
    <p class="muted">{$t.bilans.noCandidate}</p>
  {:else}
    <div class="rows">
      {#each candidates as w (w.id)}
        <button type="button" class="row" disabled={busy} on:click={() => pick(w)}>
          <span class="row-main">
            <span class="row-title">{$kindLabel(w.kind)} · {$fmt.km(w.distance_km)}</span>
            <span class="row-sub">{$fmt.date(w.date, "short")}</span>
          </span>
          <span class="row-end"><StatusTag status={w.status} /></span>
        </button>
      {/each}
    </div>
  {/if}
</Sheet>
