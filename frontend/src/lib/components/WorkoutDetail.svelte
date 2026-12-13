<!-- A planned session: figures, steps, notes and its actions. Shown in the
     side sheet, or as a full page when its URL is opened directly. -->
<script lang="ts">
  import { onMount } from "svelte";
  import { Download, Send } from "@lucide/svelte";
  import { api } from "#lib/api.ts";
  import { errText, fmt, kindLabel, t } from "#lib/i18n/index.ts";
  import { planStore } from "#lib/stores/plan.ts";
  import { todayStore } from "#lib/stores/today.ts";
  import Dialog from "./Dialog.svelte";
  import StatusTag from "./StatusTag.svelte";
  import StepList from "./StepList.svelte";
  import type { HealthResponse, Workout, WorkoutStatus } from "#lib/types.ts";

  export let workout: Workout;

  // Local copy: actions below refresh it without leaving the sheet.
  let w = workout;
  $: w = workout;

  let swapOpen = false;
  let statusOpen = false;
  let pushState: "idle" | "pushing" | "ok" | "error" = "idle";
  let pushError = "";
  let health: HealthResponse | null = null;

  onMount(async () => {
    planStore.load();
    try { health = await api.health(); } catch { /* the send button stays off */ }
  });

  $: garminAvailable = health?.garmin === "ok";
  $: week = $planStore.data?.weeks.find((x) => x.id === w.week_id);
  $: weekWorkouts = week ? week.workouts.filter((x) => x.id !== w.id) : [];
  $: title = w.kind === "rest"
    ? $t.common.rest
    : [$kindLabel(w.kind), w.distance_km != null ? $fmt.km(w.distance_km) : ""].filter(Boolean).join(" · ");

  const STATUSES: WorkoutStatus[] = ["done", "partial", "skipped", "planned"];

  /** Fetches the session again and everything that lists it. */
  async function refresh() {
    w = await api.getWorkout(w.id);
    await Promise.all([planStore.load({ force: true }), todayStore.load()]);
  }

  async function pushToGarmin() {
    pushState = "pushing";
    pushError = "";
    try {
      await api.pushWorkout(w.id);
      pushState = "ok";
      setTimeout(() => (pushState = "idle"), 2500);
    } catch (e) {
      pushState = "error";
      pushError = $errText(e);
    }
  }

  async function doSwap(target: Workout) {
    await api.swapWorkouts(w.id, target.id);
    swapOpen = false;
    await refresh();
  }

  async function mark(status: WorkoutStatus) {
    await api.patchWorkout(w.id, { status });
    statusOpen = false;
    await refresh();
  }

  async function reset() {
    await api.resetWorkout(w.id);
    statusOpen = false;
    await refresh();
  }
</script>

<div class="sheet-head">
  <h2>{title}</h2>
  <p class="muted">
    {$fmt.date(w.date, "long")}{#if week}{" · "}{$t.common.week(week.number)}{" · "}{week.phase}{/if}
  </p>
</div>

<div class="stack">
  <div class="split">
    <StatusTag status={w.status} always />
    {#if w.date !== w.original_date}
      <span class="hint">{$t.workout.moved($fmt.date(w.original_date, "day"))}</span>
    {/if}
  </div>

  {#if w.structure}
    <div class="stats">
      <div class="stat">
        <span class="eyebrow">{$t.workout.distance}</span>
        <span class="figure">{$fmt.num(w.distance_km ?? w.structure.total_distance_km)} <small>km</small></span>
      </div>
      {#if w.structure.estimated_duration_s}
        <div class="stat">
          <span class="eyebrow">{$t.workout.duration}</span>
          <span class="figure">{$t.workout.about(Math.round(w.structure.estimated_duration_s / 60))}</span>
        </div>
      {/if}
    </div>
  {/if}

  <div class="actions">
    {#if w.kind !== "rest"}
      <button type="button" class="btn" on:click={pushToGarmin}
              disabled={!garminAvailable || pushState === "pushing"}>
        <Send size={16} />
        {pushState === "pushing" ? $t.workout.sending : pushState === "ok" ? $t.workout.sent : $t.workout.send}
      </button>
    {/if}
    <button type="button" class="btn btn-quiet" on:click={() => (swapOpen = true)}>{$t.workout.reschedule}</button>
    <button type="button" class="btn btn-quiet" on:click={() => (statusOpen = true)}>{$t.workout.status}</button>
  </div>
  {#if pushError}
    <p class="form-error" role="alert">{pushError}</p>
  {:else if health && !garminAvailable && w.kind !== "rest"}
    <p class="hint">{$t.workout.garminOff}</p>
  {/if}
</div>

{#if w.structure && w.structure.steps.length > 0}
  <section>
    <h3>{$t.workout.structure}</h3>
    <StepList steps={w.structure.steps} />
  </section>
{/if}

{#if w.description && w.kind !== "rest"}
  <section>
    <h3>{$t.workout.notes}</h3>
    <p class="notes">{w.description}</p>
  </section>
{/if}

{#if w.kind !== "rest" && w.structure}
  <section>
    <h3>{$t.workout.exports}</h3>
    <a class="btn btn-quiet btn-sm" href="/api/workouts/{w.id}/fit" download>
      <Download size={15} /> {$t.workout.fitFile}
    </a>
  </section>
{/if}

<Dialog bind:open={swapOpen} title={$t.workout.swapTitle}>
  <p class="hint">{$t.workout.swapHelp}</p>
  <div class="rows">
    {#each weekWorkouts as other (other.id)}
      <button type="button" class="row" class:row-dashed={other.kind === "rest"} on:click={() => doSwap(other)}>
        <span class="row-day">{$fmt.date(other.date, "weekdayDay")}</span>
        <span class="row-main">
          {other.kind === "rest" ? $t.common.rest : `${$kindLabel(other.kind)} · ${$fmt.km(other.distance_km)}`}
        </span>
      </button>
    {/each}
  </div>
  <button type="button" class="btn btn-quiet" on:click={() => (swapOpen = false)}>{$t.common.cancel}</button>
</Dialog>

<Dialog bind:open={statusOpen} title={$t.workout.changeStatus}>
  <div class="seg" style="grid-auto-flow: row; grid-template-columns: 1fr 1fr;">
    {#each STATUSES as s}
      <button type="button" aria-pressed={w.status === s} on:click={() => mark(s)}>{$t.status[s]}</button>
    {/each}
  </div>
  <button type="button" class="btn btn-quiet" on:click={reset}>{$t.workout.resetDay}</button>
  <button type="button" class="btn btn-quiet" on:click={() => (statusOpen = false)}>{$t.common.cancel}</button>
</Dialog>
