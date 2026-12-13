<script lang="ts">
  import { onMount } from "svelte";
  import { ArrowRight } from "@lucide/svelte";
  import { NO_WEEK, todayStore } from "#lib/stores/today.ts";
  import { NO_PLAN, planStore } from "#lib/stores/plan.ts";
  import { fmt, kindLabel, t } from "#lib/i18n/index.ts";
  import { openDetail } from "#lib/detail.ts";
  import { daysBetween, todayIso } from "#lib/utils/format.ts";
  import Countdown from "#lib/components/Countdown.svelte";
  import StatusTag from "#lib/components/StatusTag.svelte";
  import TopBar from "#lib/components/TopBar.svelte";
  import WorkoutRow from "#lib/components/WorkoutRow.svelte";
  import type { Workout } from "#lib/types.ts";

  onMount(() => planStore.load());

  $: data = $todayStore.data;
  $: loading = $todayStore.loading && !data;
  $: weekCount = $planStore.data?.weeks.length ?? 0;
  $: today = data?.today ?? null;
  $: noPlan = !data && ($todayStore.code === NO_PLAN || $planStore.code === NO_PLAN);
  // The plan exists but today is outside it: before its first week, or after the race.
  $: outside = !data && !noPlan && $todayStore.code === NO_WEEK;
  $: firstDay = $planStore.data?.weeks[0]?.start_date ?? null;
  $: notStarted = firstDay != null && firstDay > todayIso();
  $: over = $planStore.data != null && $planStore.data.plan.race_date < todayIso();

  $: restOfWeek = ((): Workout[] => {
    if (!data || !today || !$planStore.data) return [];
    const week = $planStore.data.weeks.find((w) => w.number === data!.week.number);
    if (!week) return [];
    return week.workouts.filter((w) => w.date > today!.date);
  })();

  $: weekShare = data && data.km_planned_this_week > 0
    ? Math.min(100, (data.km_this_week / data.km_planned_this_week) * 100)
    : 0;

  function headline(w: Workout): string {
    if (w.kind === "rest") return $t.today.restTitle;
    if (w.kind === "race") return $t.today.raceTitle;
    return w.distance_km != null ? `${$kindLabel(w.kind)} · ${$fmt.km(w.distance_km)}` : $kindLabel(w.kind);
  }

  /** "Z2 · ~45 min" for a simple session, when the plan says so. */
  function summarizeTarget(w: Workout): string {
    const first = w.structure?.steps[0];
    if (!w.structure || !first || first.type !== "active" || first.target?.kind !== "hr_zone") return "";
    const minutes = Math.round((w.structure.estimated_duration_s ?? 0) / 60);
    return minutes > 0 ? `${first.target.zone} · ~${minutes} min` : first.target.zone;
  }
</script>

<TopBar title={$t.today.title}>
  {#if data}<Countdown days={data.days_to_race} />{/if}
</TopBar>

{#if loading}
  <p class="muted">{$t.common.loading}</p>
{:else if noPlan}
  <div class="empty empty-dashed">
    <p class="headline">{$t.noPlan.title}</p>
    <p class="muted">{$t.noPlan.help}</p>
    <a class="btn" href="/plan/new">{$t.noPlan.create}</a>
  </div>
{:else if outside}
  <div class="empty empty-dashed">
    {#if notStarted && firstDay}
      <p class="headline">{$t.noPlan.notStarted($fmt.date(firstDay, "long"))}</p>
      <p class="muted">{$t.noPlan.notStartedHelp}</p>
    {:else if over}
      <p class="headline">{$t.noPlan.over}</p>
      <p class="muted">{$t.noPlan.overHelp}</p>
    {:else}
      <p class="headline">{$t.noPlan.nothingToday}</p>
    {/if}
    <div class="actions">
      <a class="btn btn-quiet" href="/plan">{$t.noPlan.seePlan}</a>
      {#if over}<a class="btn" href="/plan/new">{$t.noPlan.create}</a>{/if}
    </div>
  </div>
{:else if !data}
  <div class="empty">
    <p class="subhead">{$t.today.loadError}</p>
    <button type="button" class="btn btn-quiet" on:click={() => todayStore.load()}>{$t.common.retry}</button>
  </div>
{:else}
  <div class="page">
    <p class="lead">
      {[
        today ? $fmt.date(today.date, "long") : "",
        weekCount ? $t.common.weekOf(data.week.number, weekCount) : $t.common.week(data.week.number),
        data.week.phase,
      ].filter(Boolean).join(" · ")}
    </p>
    {#if $todayStore.stale && !$todayStore.loading}
      <p class="note">{$t.today.stale}</p>
    {/if}

    {#if today}
      {#if today.kind === "rest"}
        <section class="surface-block today-card">
          <h2 class="headline">{headline(today)}</h2>
          <p class="muted">{$t.today.tips.rest}</p>
        </section>
      {:else}
        <a class="surface-block today-card" href="/workout/{today.id}" on:click={(e) => openDetail(e, "workout")}>
          <div class="split">
            <h2 class="headline">{headline(today)}</h2>
            <StatusTag status={today.status} />
          </div>
          {#if $t.today.tips[today.kind]}<p class="muted">{$t.today.tips[today.kind]}</p>{/if}
          <span class="link" style="justify-self: start;">{$t.today.open}</span>
        </a>
      {/if}
    {/if}

    {#if data.next_workout}
      {@const next = data.next_workout}
      <a class="row" href="/workout/{next.id}" on:click={(e) => openDetail(e, "workout")}>
        <span class="row-main">
          <span class="row-sub">
            {today && daysBetween(today.date, next.date) === 1 ? $t.today.tomorrow : $t.today.next}
            · {$fmt.date(next.date, "short")}
          </span>
          <span class="subhead">{$kindLabel(next.kind)} · {$fmt.km(next.distance_km)}</span>
          {#if summarizeTarget(next)}<span class="row-sub">{summarizeTarget(next)}</span>{/if}
        </span>
        <span class="row-end"><ArrowRight size={18} /></span>
      </a>
    {/if}

    <section class="surface-block stack-sm">
      <div class="split">
        <span class="eyebrow">{$t.today.thisWeek}</span>
        <span class="figure">
          {$fmt.num(data.km_this_week)} <small>/ {$fmt.num(data.km_planned_this_week)} km</small>
        </span>
      </div>
      <span class="meter"><i style="width: {weekShare}%"></i></span>
    </section>

    {#if restOfWeek.length > 0}
      <section>
        <h2 class="section-title">{$t.today.restOfWeek}</h2>
        <div class="rows">
          {#each restOfWeek as w (w.id)}
            <WorkoutRow workout={w} />
          {/each}
        </div>
      </section>
    {/if}
  </div>
{/if}
