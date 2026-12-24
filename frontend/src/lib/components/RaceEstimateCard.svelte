<!-- The race time the recent key sessions point to, against the goal, and how
     it moved week after week. -->
<script lang="ts">
  import { fmt, t } from "#lib/i18n/index.ts";
  import { isHalf } from "#lib/tuneup.ts";
  import { gapParts, series, side } from "#lib/estimate.ts";
  import { clock } from "#lib/splits.ts";
  import type { RaceEstimate } from "#lib/types.ts";
  import Sparkline from "./Sparkline.svelte";

  export let estimate: Extract<RaceEstimate, { available: true }>;

  $: weeksOfWindow = Math.round(estimate.window_days / 7);
  $: gap = (a: number, b: number) => { const g = gapParts(a - b); return $t.estimate.gap(g.min, g.s); };
  $: values = series(estimate.weeks);
  $: now = estimate.estimate_s;
  $: vsGoal = now != null && estimate.goal_s ? side(now, estimate.goal_s) : null;
  $: vsBefore = now != null && estimate.previous_s != null ? side(now, estimate.previous_s) : null;
</script>

<section class="surface-block stack-sm">
  <div class="split">
    <span class="eyebrow">{$t.estimate.title}</span>
    {#if now != null}
      <span class="figure">
        {clock(now)}
        {#if estimate.goal_s}<small>/ {$t.estimate.goal(clock(estimate.goal_s))}</small>{/if}
      </span>
    {/if}
  </div>
  {#if now == null}
    <p class="hint">{$t.estimate.none(weeksOfWindow)}</p>
  {:else}
    <div class="estimate-lines">
      {#if vsGoal != null && estimate.goal_s}
        <span class="tag" data-tone={vsGoal <= 0 ? "ink" : "outline"}>
          {vsGoal === 0 ? $t.estimate.onGoal : vsGoal < 0 ? $t.estimate.under(gap(now, estimate.goal_s)) : $t.estimate.over(gap(now, estimate.goal_s))}
        </span>
      {/if}
      {#if vsBefore != null && estimate.previous_s != null}
        <span class="small muted">
          {vsBefore === 0 ? $t.estimate.steady : vsBefore < 0 ? $t.estimate.faster(gap(now, estimate.previous_s)) : $t.estimate.slower(gap(now, estimate.previous_s))}
        </span>
      {/if}
    </div>
    {#if values.length >= 2}
      <!-- Inverted: the line goes up when the time comes down. -->
      <Sparkline {values} invert height={40} ariaLabel={$t.estimate.chart} />
      <div class="split hint num">
        <span>{$t.common.week(estimate.weeks.find((w) => w.estimate_s != null)?.week_number ?? 1)} · {clock(values[0])}</span>
        <span>{$t.common.week(estimate.weeks.findLast((w) => w.estimate_s != null)?.week_number ?? 1)} · {clock(values[values.length - 1])}</span>
      </div>
    {/if}
    {#if estimate.tuneup}
      <p class="hint">
        {$t.estimate.basisRace(
          isHalf(estimate.tuneup.distance_km) ? $t.estimate.half : $fmt.km(estimate.tuneup.distance_km).replace(/[.,]0 /, " "),
          $fmt.date(estimate.tuneup.date, "long"), clock(estimate.tuneup.time_s), estimate.sessions,
        )}
      </p>
    {:else}
      <p class="hint">{$t.estimate.basis(estimate.sessions, weeksOfWindow)}</p>
    {/if}
  {/if}
</section>
