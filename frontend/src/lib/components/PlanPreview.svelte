<!-- The draft of a new plan: key figures, zones, then one row per week that
     unfolds into its sessions. -->
<script lang="ts">
  import { ChevronDown } from "@lucide/svelte";
  import { fmt, kindLabel, t } from "#lib/i18n/index.ts";
  import type { DraftWeek, DraftWorkout, PlanDraft } from "#lib/types.ts";

  export let draft: PlanDraft;

  const DAYS = [1, 2, 3, 4, 5, 6, 7];
  const ZONES = ["Z1", "Z2", "Z3", "Z4", "Z5"];

  let open = new Set<number>();
  function toggle(n: number) {
    if (open.has(n)) open.delete(n);
    else open.add(n);
    open = open;
  }

  $: maxKm = Math.max(1, ...draft.weeks.map((w) => w.planned_km));
  $: capped = draft.total_weeks >= 30;

  const byDay = (w: DraftWeek, day: number): DraftWorkout | undefined =>
    w.workouts.find((x) => x.day_of_week === day);
  const runs = (w: DraftWeek) =>
    w.workouts.filter((x) => x.kind !== "rest").sort((a, b) => a.date.localeCompare(b.date));
</script>

<section class="surface-block stack">
  <div class="stats">
    <div class="stat"><span class="eyebrow">{$t.wizard.preview.weeks}</span><span class="figure">{draft.total_weeks}</span></div>
    <div class="stat"><span class="eyebrow">{$t.wizard.preview.sessions}</span><span class="figure">{draft.sessions}</span></div>
    <div class="stat"><span class="eyebrow">{$t.wizard.preview.totalKm}</span><span class="figure">{$fmt.num(draft.total_km, 0)} <small>km</small></span></div>
    <div class="stat"><span class="eyebrow">{$t.wizard.preview.peakKm}</span><span class="figure">{$fmt.num(draft.peak_km, 0)} <small>km</small></span></div>
    <div class="stat"><span class="eyebrow">{$t.wizard.preview.start}</span><span class="figure">{$fmt.date(draft.start_date, "day")}</span></div>
    <div class="stat"><span class="eyebrow">{$t.wizard.preview.pace}</span><span class="figure">{draft.target_pace} <small>/km</small></span></div>
    <div class="stat">
      <span class="eyebrow">{$t.wizard.preview.vma}</span>
      <span class="figure">
        {$fmt.num(draft.vma_kmh)} <small>km/h{draft.vma_estimated ? ` · ${$t.wizard.preview.estimated}` : ""}</small>
      </span>
    </div>
  </div>
  {#if capped}<p class="hint">{$t.wizard.preview.capped}</p>{/if}
</section>

<section>
  <h2 class="section-title">{$t.wizard.preview.zones}</h2>
  <ul class="surface-block zone-list">
    {#each ZONES as z}
      {#if draft.zones[z]}
        <li>
          <span><span class="zone-key" data-zone={z.toLowerCase()}></span><b style="color: var(--ink);">{z}</b></span>
          <span>
            {draft.zones[z].bpm[0]}–{draft.zones[z].bpm[1]} bpm{#if draft.zones[z].pace}
              {" · "}{draft.zones[z].pace?.[0]}–{draft.zones[z].pace?.[1]}/km{/if}
          </span>
        </li>
      {/if}
    {/each}
  </ul>
</section>

<section>
  <h2 class="section-title">{$t.wizard.preview.calendar}</h2>
  <p class="hint" style="margin: -6px 0 12px;">{$t.wizard.preview.calendarHelp}</p>
  <div class="rows">
    {#each draft.weeks as w (w.number)}
      <div class="wk" data-deload={w.deload} data-phase={w.phase_key}>
        <button type="button" class="wk-head" aria-expanded={open.has(w.number)} on:click={() => toggle(w.number)}>
          <span class="wk-top">
            <span class="week-num">{String(w.number).padStart(2, "0")}</span>
            <span class="row-main">
              <span class="row-title">
                {w.phase}{#if w.deload}{" "}<span class="tag" data-tone="outline">{$t.wizard.preview.deload}</span>{/if}
              </span>
              <span class="row-sub">{$fmt.date(w.start_date, "day")} – {$fmt.date(w.end_date, "day")}</span>
            </span>
            <span class="week-km">
              <span><b>{$fmt.num(w.planned_km, 0)}</b> km</span>
              <span class="meter meter-sm"><i style="width: {(w.planned_km / maxKm) * 100}%"></i></span>
            </span>
            <span class="wk-chevron"><ChevronDown size={16} /></span>
          </span>
          <span class="wk-days">
            {#each DAYS as day}
              {@const x = byDay(w, day)}
              <span class="wk-day" data-kind={x?.kind ?? "rest"}>
                <span class="wk-dow">{$fmt.weekday(day, "narrow")}</span>
                {#if x && x.kind !== "rest"}
                  <span class="wk-kind">{$t.kindShort[x.kind] ?? x.kind}</span>
                  <span class="wk-km">{x.distance_km != null ? $fmt.num(x.distance_km) : ""}</span>
                {:else}
                  <span class="wk-kind">·</span>
                {/if}
              </span>
            {/each}
          </span>
        </button>
        {#if open.has(w.number)}
          <ul class="wk-sessions">
            {#if w.notes}<li class="hint">{w.notes}</li>{/if}
            {#each runs(w) as x}
              <li>
                <span class="row-day">{$fmt.date(x.date, "weekdayDay")}</span>
                <div class="row-main" style="white-space: normal;">
                  <p class="row-title">
                    {$kindLabel(x.kind)}{x.distance_km != null ? ` · ${$fmt.km(x.distance_km)}` : ""}
                  </p>
                  {#if x.description}<p class="row-sub notes">{x.description.replace(/^[\d.,]+ km\n/, "")}</p>{/if}
                </div>
              </li>
            {/each}
          </ul>
        {/if}
      </div>
    {/each}
  </div>
</section>
