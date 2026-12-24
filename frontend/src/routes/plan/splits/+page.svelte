<!-- Race-day split times: a table, a full-screen board to read at arm's length,
     and a wristband to print. -->
<script lang="ts">
  import { onDestroy } from "svelte";
  import { Maximize2, Printer, X } from "@lucide/svelte";
  import { planStore, NO_PLAN } from "#lib/stores/plan.ts";
  import { fmt, lang, t } from "#lib/i18n/index.ts";
  import { LOCALES } from "#lib/utils/format.ts";
  import { FUEL_DEFAULT, FUEL_RANGE, cleanFuel, clock, fitColumns, raceGoal, splits, withFuel, type Fuel, type Split } from "#lib/splits.ts";
  import TopBar from "#lib/components/TopBar.svelte";

  const STEP_KEY = "marathon-splits-step";
  const FUEL_KEY = "marathon-splits-fuel";

  $: data = $planStore.data;
  $: goal = data ? raceGoal(data) : null;

  let step: 1 | 5 = typeof localStorage !== "undefined" && localStorage.getItem(STEP_KEY) === "5" ? 5 : 1;
  function setStep(value: 1 | 5) {
    step = value;
    try { localStorage.setItem(STEP_KEY, String(value)); } catch { /* private mode */ }
  }

  // ---- fuelling: "every 40 min" or "every 7 km", kept on this device ----
  type FuelMode = "none" | Fuel["unit"];
  let fuelMode: FuelMode = "none";
  let fuelEvery: Record<Fuel["unit"], number | null> = { ...FUEL_DEFAULT };
  try {
    const saved = JSON.parse((typeof localStorage !== "undefined" && localStorage.getItem(FUEL_KEY)) || "null");
    if (saved && typeof saved === "object") {
      if (saved.mode === "min" || saved.mode === "km") fuelMode = saved.mode;
      for (const unit of ["min", "km"] as const) fuelEvery[unit] = cleanFuel(saved[unit], unit)?.every ?? FUEL_DEFAULT[unit];
    }
  } catch { /* unreadable: start without */ }
  function saveFuel() {
    try { localStorage.setItem(FUEL_KEY, JSON.stringify({ mode: fuelMode, ...fuelEvery })); } catch { /* private mode */ }
  }
  function setFuelMode(mode: FuelMode) {
    fuelMode = mode;
    if (mode !== "none" && !cleanFuel(fuelEvery[mode], mode)) fuelEvery[mode] = FUEL_DEFAULT[mode];
    saveFuel();
  }
  function setFuelEvery(unit: Fuel["unit"], text: string) {
    fuelEvery[unit] = text.trim() === "" ? null : Number(text);
    if (cleanFuel(fuelEvery[unit], unit)) saveFuel();
  }
  $: fuel = fuelMode === "none" ? null : cleanFuel(fuelEvery[fuelMode], fuelMode);

  $: rows = goal ? withFuel(splits(goal.distanceKm, goal.seconds, step), goal.distanceKm, goal.seconds, fuel) : [];
  $: fuelCount = rows.filter((r) => r.fuel).length;
  $: oneDecimal = new Intl.NumberFormat(LOCALES[$lang], { maximumFractionDigits: 1 });
  $: label = (r: Split) =>
    r.kind === "half" ? $t.splits.half : r.kind === "finish" ? $t.splits.finish : oneDecimal.format(r.km);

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

    <div class="stack-sm">
      <span class="form-label">{$t.splits.fuel}</span>
      <div class="seg" role="group" aria-label={$t.splits.fuel}>
        <button type="button" aria-pressed={fuelMode === "none"} on:click={() => setFuelMode("none")}>{$t.splits.fuelNone}</button>
        <button type="button" aria-pressed={fuelMode === "min"} on:click={() => setFuelMode("min")}>{$t.splits.fuelByTime}</button>
        <button type="button" aria-pressed={fuelMode === "km"} on:click={() => setFuelMode("km")}>{$t.splits.fuelByKm}</button>
      </div>
      {#if fuelMode !== "none"}
        {@const unit = fuelMode}
        <label class="fuel-every">
          <span>{unit === "min" ? $t.splits.fuelEveryMin : $t.splits.fuelEveryKm}</span>
          <input class="field field-sm num" type="number" inputmode="numeric" step="1"
                 min={FUEL_RANGE[unit][0]} max={FUEL_RANGE[unit][1]} aria-invalid={!fuel}
                 value={fuelEvery[unit] ?? ""} on:input={(e) => setFuelEvery(unit, e.currentTarget.value)} />
          <span>{unit}</span>
        </label>
        {#if !fuel}
          <span class="field-error">{$t.splits.fuelInvalid(FUEL_RANGE[unit][0], FUEL_RANGE[unit][1])}</span>
        {:else}
          <span class="hint">{$t.splits.fuelLegend(fuel.every, fuel.unit, fuelCount)}</span>
        {/if}
      {/if}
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
            <tr class:split-strong={r.kind === "half" || r.kind === "finish"} class:split-fuel={r.fuel}>
              <th scope="row">{label(r)}{#if r.fuel} <span class="tag" data-tone="ink">{$t.splits.fuelTag}</span>{/if}</th>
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
      {#if fuel}<span>{$t.splits.fuelBand(fuel.every, fuel.unit)}</span>{/if}
    </div>
    {#each rows as r (r.km)}
      <div class="band-row" data-kind={r.kind} data-fuel={r.fuel ? "" : undefined}><span>{#if r.fuel}<i>●</i>{/if}{label(r)}</span><b>{clock(r.seconds)}</b></div>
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
          <div class="board-row" data-kind={r.kind} data-fuel={r.fuel ? "" : undefined}><span>{#if r.fuel}<i>●</i>{/if}{label(r)}</span><b>{clock(r.seconds)}</b></div>
        {/each}
      </div>
    </div>
  {/if}
{/if}
