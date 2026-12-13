<!-- The review of one run: verdict, link to the planned session, comparison,
     zones. Shown in the side sheet, or as a full page when opened directly. -->
<script lang="ts">
  import { onMount } from "svelte";
  import { ExternalLink } from "@lucide/svelte";
  import { api } from "#lib/api.ts";
  import { errText, fmt, kindLabel, t, verdictText } from "#lib/i18n/index.ts";
  import { loadBilan, type BilanData } from "#lib/loaders.ts";
  import { activityDay, bilans } from "#lib/stores/bilans.ts";
  import { planStore } from "#lib/stores/plan.ts";
  import { todayStore } from "#lib/stores/today.ts";
  import CompareTable from "./CompareTable.svelte";
  import Dialog from "./Dialog.svelte";
  import MatchSheet from "./MatchSheet.svelte";
  import StatusTag from "./StatusTag.svelte";
  import ZoneBar from "./ZoneBar.svelte";
  import type { WorkoutStatus } from "#lib/types.ts";

  export let data: BilanData;

  // Local copy: actions below refresh it without leaving the sheet.
  let d = data;
  $: d = data;
  $: activity = d.activity;
  $: workout = d.workout;

  let statusOpen = false;
  let matchOpen = false;
  let error = "";

  onMount(() => planStore.load());

  $: zoneBounds = Object.fromEntries(
    Object.entries(d.phys?.zones ?? {}).map(([k, v]) => [k, v.bpm]),
  ) as Record<string, [number, number]>;
  $: day = activityDay(activity);
  $: linked = activity.workout_id !== null;

  const STATUSES: WorkoutStatus[] = ["done", "partial", "skipped", "planned"];

  async function refresh() {
    d = await loadBilan(activity.id);
    await Promise.all([bilans.load(), planStore.load({ force: true }), todayStore.load()]);
  }

  async function run(action: () => Promise<unknown>) {
    error = "";
    try {
      await action();
    } catch (e) {
      error = $errText(e);
    }
  }

  const setStatus = (s: WorkoutStatus) =>
    run(async () => {
      if (!workout) return;
      await api.patchWorkout(workout.id, { status: s });
      statusOpen = false;
      await refresh();
    });

  const unlink = () =>
    run(async () => {
      await bilans.unmatch(activity.id);
      await refresh();
    });

  const link = (workoutId: number) =>
    run(async () => {
      await bilans.match(activity.id, workoutId);
      await refresh();
    });
</script>

<div class="sheet-head">
  {#if activity.verdict}
    <h2>
      {$t.bilans.execution}
      <span class:danger={activity.verdict.severity === 2}>{$verdictText.label(activity.verdict.verdict)}</span>
    </h2>
  {:else}
    <h2>{linked ? $kindLabel(workout?.kind ?? "") || $t.bilans.freeRun : $t.bilans.noVerdictTitle}</h2>
  {/if}
  <p class="muted">
    {$fmt.date(day, "long")} · {$fmt.kmFromMeters(activity.distance_m)} · {$fmt.duration(activity.duration_s)}
  </p>
</div>

{#if activity.verdict && activity.verdict.messages.length > 0}
  <ul class="stack-sm">
    {#each activity.verdict.messages as m}
      <li class="note">{$verdictText.message(m)}</li>
    {/each}
  </ul>
{/if}

<div class="surface-block stack">
  {#if linked}
    <div class="split">
      <div>
        <p class="eyebrow">{$t.bilans.linkedTo}</p>
        <p class="row-title">
          {#if workout}
            {$kindLabel(workout.kind)} · {$fmt.km(workout.distance_km)}
            <span class="muted" style="font-weight: 400;"> · {$fmt.date(workout.date, "day")}</span>
          {:else}—{/if}
        </p>
        {#if activity.match_source}
          <p class="hint">{activity.match_source === "manual" ? $t.bilans.linkManual : $t.bilans.linkAuto}</p>
        {/if}
      </div>
      {#if workout}<StatusTag status={workout.status} always />{/if}
    </div>
    {#if d.workoutMissing}
      <p class="hint">{$t.bilans.workoutGone}</p>
    {/if}
    <div class="actions">
      {#if workout && workout.status !== "done"}
        <button type="button" class="btn" on:click={() => setStatus("done")}>{$t.bilans.validate}</button>
      {/if}
      {#if workout}
        <button type="button" class="btn btn-quiet" on:click={() => (statusOpen = true)}>{$t.workout.status}</button>
      {/if}
      <button type="button" class="btn btn-quiet" on:click={unlink}>{$t.bilans.unlink}</button>
    </div>
  {:else}
    <div class="split">
      <div>
        <p class="row-title">{$t.bilans.freeRun}</p>
        <p class="hint">{$t.bilans.noVerdictHelp}</p>
      </div>
      <button type="button" class="btn" on:click={() => (matchOpen = true)}>{$t.bilans.match}</button>
    </div>
  {/if}
  {#if error}<p class="form-error" role="alert">{error}</p>{/if}
</div>

<CompareTable {activity} {workout} />

<ZoneBar hrZones={activity.hr_zones} hrZonesPlan={activity.hr_zones_plan}
         {zoneBounds} totalDurationS={activity.duration_s} />

<div>
  <a class="link" href="https://connect.garmin.com/modern/activity/{encodeURIComponent(activity.id)}"
     target="_blank" rel="noopener noreferrer">
    {$t.bilans.seeOnGarmin} <ExternalLink size={14} style="display: inline; vertical-align: -2px;" />
  </a>
</div>

<Dialog bind:open={statusOpen} title={$t.workout.changeStatus}>
  <div class="seg" style="grid-auto-flow: row; grid-template-columns: 1fr 1fr;">
    {#each STATUSES as s}
      <button type="button" aria-pressed={workout?.status === s} on:click={() => setStatus(s)}>{$t.status[s]}</button>
    {/each}
  </div>
  <button type="button" class="btn btn-quiet" on:click={() => (statusOpen = false)}>{$t.common.cancel}</button>
</Dialog>

<MatchSheet bind:open={matchOpen} {activity} weeks={$planStore.data?.weeks ?? []} onPick={link} />
