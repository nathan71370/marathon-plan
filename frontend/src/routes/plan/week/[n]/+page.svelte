<script lang="ts">
  import { planStore } from "#lib/stores/plan.ts";
  import { fmt, t } from "#lib/i18n/index.ts";
  import TopBar from "#lib/components/TopBar.svelte";
  import WorkoutRow from "#lib/components/WorkoutRow.svelte";

  export let data: { weekNumber: number };
  $: week = $planStore.data?.weeks.find((w) => w.number === data.weekNumber);
</script>

<TopBar title={$t.common.week(data.weekNumber)} back="/plan" backLabel={$t.week.backToPlan} />

{#if week}
  <div class="page">
    <p class="lead">
      {week.phase} · {$fmt.date(week.start_date, "day")} – {$fmt.date(week.end_date, "day")}
      · <span class="num">{$fmt.num(week.planned_km)} km</span> {$t.week.planned}
    </p>
    {#if week.notes}
      <p class="note">{week.notes}</p>
    {/if}
    <div class="rows">
      {#each week.workouts as w (w.id)}
        <WorkoutRow workout={w} />
      {/each}
    </div>
  </div>
{:else if $planStore.data}
  <div class="empty"><p class="subhead">{$t.week.notFound}</p></div>
{:else}
  <p class="muted">{$planStore.error ? $t.plan.loadError : $t.common.loading}</p>
{/if}
