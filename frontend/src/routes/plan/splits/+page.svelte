<!-- Race-day split times: a table, a full-screen board to read at arm's length,
     and a wristband to print. -->
<script lang="ts">
  import { onDestroy } from "svelte";
  import { Maximize2, Printer, X } from "@lucide/svelte";
  import { planStore, NO_PLAN } from "#lib/stores/plan.ts";
  import { fmt, t } from "#lib/i18n/index.ts";
  import { clock, fitColumns, raceGoal, splits, type Split } from "#lib/splits.ts";
  import TopBar from "#lib/components/TopBar.svelte";

  const STEP_KEY = "marathon-splits-step";

  $: data = $planStore.data;
  $: goal = data ? raceGoal(data) : null;

  let step: 1 | 5 = typeof localStorage !== "undefined" && localStorage.getItem(STEP_KEY) === "5" ? 5 : 1;
  function setStep(value: 1 | 5) {
    step = value;
    try { localStorage.setItem(STEP_KEY, String(value)); } catch { /* private mode */ }
  }

  $: rows = goal ? splits(goal.distanceKm, goal.seconds, step) : [];
  $: label = (r: Split) =>
    r.kind === "half" ? $t.splits.half : r.kind === "finish" ? $t.splits.finish : String(r.km);

  // ---- full screen ----
  let board = false;
  let width = 0;
  let height = 0;
  let wakeLock: { release: () => Promise<void> } | null = null;
  // The header of the board takes about 64 px; the rest is for the rows.
  $: fit = fitColumns(rows.length, Math.max(0, width - 24), Math.max(0, height - 88));

  async function openBoard() {
    board = true;
    // Best effort: the board also works as a plain overlay (iPhone has no full screen).
    try { await document.documentElement.requestFullscreen?.(); } catch { /* refused */ }
    try { wakeLock = (await (navigator as any).wakeLock?.request("screen")) ?? null; } catch { /* refused */ }
  }
  function closeBoard() {
    board = false;
    wakeLock?.release().catch(() => {});
    wakeLock = null;
    if (typeof document !== "undefined" && document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }
  function onFullscreenChange() {
    // Left with the browser's own gesture or key.
    if (board && !document.fullscreenElement) closeBoard();
  }
  function onKey(e: KeyboardEvent) {
    if (board && e.key === "Escape") closeBoard();
  }
  onDestroy(() => { if (board) closeBoard(); });
</script>

<svelte:window bind:innerWidth={width} bind:innerHeight={height} on:keydown={onKey} />
<svelte:document on:fullscreenchange={onFullscreenChange} />

<TopBar title={$t.splits.title} back="/plan" backLabel={$t.week.backToPlan} compact />

{#if !data}
  {#if $planStore.code === NO_PLAN}
    <div class="empty empty-dashed">
      <p class="headline">{$t.noPlan.title}</p>
      <a class="btn" href="/plan/new">{$t.noPlan.create}</a>
    </div>
  {:else}
    <p class="muted">{$planStore.error ? $t.plan.loadError : $t.common.loading}</p>
  {/if}
{:else if !goal}
  <div class="empty empty-dashed">
    <p class="subhead">{$t.splits.noGoal}</p>
    <p class="muted">{$t.splits.noGoalHelp}</p>
  </div>
{:else}
  <div class="page splits-page no-print">
    <p class="lead">
      {data.plan.race_name} · {$fmt.km(goal.distanceKm)}<br />
      {$t.splits.lead(clock(goal.seconds), $fmt.pace(goal.seconds / goal.distanceKm))}
    </p>

    <div class="seg" role="group" aria-label={$t.splits.step}>
      <button type="button" aria-pressed={step === 1} on:click={() => setStep(1)}>{$t.splits.everyKm}</button>
      <button type="button" aria-pressed={step === 5} on:click={() => setStep(5)}>{$t.splits.every5}</button>
    </div>

    <div class="actions">
      <button type="button" class="btn" on:click={openBoard}><Maximize2 size={16} /> {$t.splits.fullscreen}</button>
      <button type="button" class="btn btn-quiet" on:click={() => window.print()}><Printer size={16} /> {$t.splits.print}</button>
    </div>

    <div class="table-wrap">
      <table class="table">
        <thead>
          <tr><th scope="col">{$t.splits.mark}</th><th scope="col">{$t.splits.time}</th></tr>
        </thead>
        <tbody>
          {#each rows as r (r.km)}
            <tr class:split-strong={r.kind !== "km"}>
              <th scope="row">{label(r)}</th>
              <td>{clock(r.seconds)}</td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
    <p class="hint">{$t.splits.printHelp}</p>
  </div>

  <!-- What the printer gets: only this strip. -->
  <div class="band" data-step={step} aria-hidden="true">
    <div class="band-head">
      <b>{data.plan.race_name}</b>
      <span>{clock(goal.seconds)} · {$fmt.pace(goal.seconds / goal.distanceKm)}</span>
    </div>
    {#each rows as r (r.km)}
      <div class="band-row" data-kind={r.kind}><span>{label(r)}</span><b>{clock(r.seconds)}</b></div>
    {/each}
  </div>

  {#if board}
    <div class="board" role="dialog" aria-modal="true" aria-label={$t.splits.title}>
      <div class="board-head">
        <span class="board-goal">{clock(goal.seconds)}</span>
        <span class="board-pace">{$fmt.pace(goal.seconds / goal.distanceKm)}</span>
        <button type="button" class="back board-close" aria-label={$t.splits.exit} title={$t.splits.exit} on:click={closeBoard}>
          <X size={20} />
        </button>
      </div>
      <div class="board-grid" style="--cols: {fit.cols}; --per: {fit.perCol}; font-size: {fit.font}px;">
        {#each rows as r (r.km)}
          <div class="board-row" data-kind={r.kind}><span>{label(r)}</span><b>{clock(r.seconds)}</b></div>
        {/each}
      </div>
    </div>
  {/if}
{/if}
