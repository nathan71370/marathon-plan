<script lang="ts">
  import { onMount } from "svelte";
  import { ChevronRight, Sparkles, Timer } from "@lucide/svelte";
  import { api } from "#lib/api.ts";
  import { NO_PLAN, planStore } from "#lib/stores/plan.ts";
  import { proposalStore } from "#lib/stores/proposal.ts";
  import { fmt, t } from "#lib/i18n/index.ts";
  import { todayIso } from "#lib/utils/format.ts";
  import { raceGoal } from "#lib/splits.ts";
  import Countdown from "#lib/components/Countdown.svelte";
  import RaceEstimateCard from "#lib/components/RaceEstimateCard.svelte";
  import RecalcSheet from "#lib/components/RecalcSheet.svelte";
  import TopBar from "#lib/components/TopBar.svelte";
  import TuneUps from "#lib/components/TuneUps.svelte";
  import type { RaceEstimate, SyncStatus, Week } from "#lib/types.ts";

  $: data = $planStore.data;
  $: proposal = $proposalStore.proposal;

  let syncStatus: SyncStatus | null = null;
  let recalcOpen = false;
  let estimate: RaceEstimate | null = null;

  async function loadEstimate() {
    try { estimate = await api.getRaceEstimate(); } catch { /* the card is optional */ }
  }

  async function loadSyncStatus() {
    try { syncStatus = await api.getSyncStatus(); } catch { /* the hint is optional */ }
  }

  // A tune-up race rewrites its week and moves the estimate.
  function onTuneUpChanged() {
    planStore.load({ force: true });
    loadEstimate();
    loadSyncStatus();
  }

  onMount(() => {
    loadSyncStatus();
    loadEstimate();
    // Shows a pending or ready proposal again when the page is reopened.
    proposalStore.load();
  });

  const today = todayIso();
  const isActive = (w: Week) => w.start_date <= today && today <= w.end_date;
  const isPast = (w: Week) => w.end_date < today;

  $: currentWeek = data?.weeks.find(isActive)?.number ?? 0;
  $: maxKm = Math.max(1, ...(data?.weeks.map((w) => w.planned_km) ?? []));
  $: share = data && data.stats.total_km_planned > 0
    ? Math.min(100, (data.stats.total_km_done / data.stats.total_km_planned) * 100)
    : 0;
</script>

<TopBar title={$t.plan.title}>
  {#if data}<Countdown days={data.stats.days_to_race} />{/if}
</TopBar>

{#if !data}
  {#if $planStore.code === NO_PLAN}
    <div class="empty empty-dashed">
      <p class="headline">{$t.noPlan.title}</p>
      <p class="muted">{$t.noPlan.help}</p>
      <a class="btn" href="/plan/new">{$t.noPlan.create}</a>
    </div>
  {:else if $planStore.error}
    <div class="empty">
      <p class="subhead">{$t.plan.loadError}</p>
      <button type="button" class="btn btn-quiet" on:click={() => planStore.load({ force: true })}>{$t.common.retry}</button>
    </div>
  {:else}
    <p class="muted">{$t.common.loading}</p>
  {/if}
{:else}
  <div class="page">
    <section class="surface-block stack">
      <div>
        <h2 class="headline">{data.plan.race_name}</h2>
        <p class="muted" style="margin-top: 6px;">
          {[
            $fmt.date(data.plan.race_date, "full"),
            data.plan.goal_time ? `${$t.plan.goal} ${data.plan.goal_time}` : "",
            data.plan.target_pace ? (data.plan.target_pace.includes("/") ? data.plan.target_pace : `${data.plan.target_pace}/km`) : "",
          ].filter(Boolean).join(" · ")}
        </p>
      </div>
      {#if raceGoal(data)}
        <div><a class="btn btn-quiet btn-sm" href="/plan/splits"><Timer size={15} /> {$t.plan.splits}</a></div>
      {/if}
      <div class="stack-sm">
        <div class="split">
          <span class="eyebrow">{$t.plan.progress}</span>
          <span class="figure">
            {$fmt.num(data.stats.total_km_done, 0)} <small>/ {$fmt.num(data.stats.total_km_planned, 0)} km</small>
          </span>
        </div>
        <span class="meter"><i style="width: {share}%"></i></span>
        {#if currentWeek}
          <p class="hint">{$t.common.weekOf(currentWeek, data.weeks.length)}</p>
        {/if}
      </div>
    </section>

    {#if estimate?.available}
      <RaceEstimateCard {estimate} />
    {/if}

    <!-- Only once something has been sent: a plan never sent has nothing to send "again". -->
    {#if syncStatus && syncStatus.last_sync_at && syncStatus.out_of_sync > 0}
      <a class="note" href="/settings">{$t.plan.outOfSync(syncStatus.out_of_sync)} →</a>
    {/if}

    {#if proposal?.status === "running"}
      <div class="banner">
        <span class="row-title">{$t.plan.recalcRunning}</span>
        <button type="button" class="btn btn-quiet btn-sm" on:click={() => (recalcOpen = true)}>{$t.plan.review}</button>
      </div>
    {:else if proposal?.status === "ready"}
      <div class="banner">
        <span class="row-title">{$t.plan.recalcReady(proposal.changes.length)}</span>
        <button type="button" class="btn btn-sm" on:click={() => (recalcOpen = true)}>{$t.plan.review}</button>
      </div>
    {:else if proposal?.status === "failed"}
      <div class="banner">
        <span class="row-title">{$t.plan.recalcFailed}</span>
        <button type="button" class="btn btn-quiet btn-sm" on:click={() => (recalcOpen = true)}>{$t.plan.review}</button>
      </div>
    {/if}

    <TuneUps raceDate={data.plan.race_date} raceKm={raceGoal(data)?.distanceKm ?? null} on:changed={onTuneUpChanged} />

    <section>
      <div class="section-head">
        <h2 class="section-title">{$t.plan.weeks}</h2>
        <button type="button" class="btn btn-quiet btn-sm" on:click={() => (recalcOpen = true)}>
          <Sparkles size={15} /> {$t.plan.recalc}
        </button>
      </div>
      <div class="rows">
        {#each data.weeks as w (w.id)}
          <a class="row" class:row-past={isPast(w)} href="/plan/week/{w.number}"
             aria-current={isActive(w) ? "step" : undefined}>
            <span class="week-num">{String(w.number).padStart(2, "0")}</span>
            <span class="row-main">
              <span class="row-title">{w.phase}</span>
              <span class="row-sub">{$fmt.date(w.start_date, "day")} – {$fmt.date(w.end_date, "day")}</span>
            </span>
            {#if isActive(w)}<span class="tag" data-tone="ink">{$t.plan.now}</span>{/if}
            <span class="week-km">
              <span><b>{$fmt.num(w.planned_km)}</b> km</span>
              <span class="meter meter-sm"><i style="width: {(w.planned_km / maxKm) * 100}%"></i></span>
            </span>
            <span class="row-end"><ChevronRight size={16} /></span>
          </a>
        {/each}
      </div>
    </section>
  </div>
{/if}

<RecalcSheet bind:open={recalcOpen} on:changed={loadSyncStatus} />
