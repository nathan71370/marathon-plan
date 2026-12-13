<script lang="ts">
  import { fmt, t } from "#lib/i18n/index.ts";
  import TrendCard from "./TrendCard.svelte";
  import type { StatsTrends } from "#lib/types.ts";

  export let trends: StatsTrends | null;
  export let loaded: boolean;

  $: driftValuesPct = trends?.cardiac_drift_trend.map((p) => p.value * 100) ?? [];
  $: paceValues = trends?.easy_pace_trend.map((p) => p.value) ?? [];
  $: volValues = trends?.weekly_volume_trend.map((p) => p.value) ?? [];
</script>

{#if !loaded}
  <p class="muted">{$t.common.loading}</p>
{:else if !trends || driftValuesPct.length + paceValues.length + volValues.length === 0}
  <div class="empty">
    <p class="subhead">{$t.bilans.trends.empty}</p>
    <p class="muted">{$t.bilans.trends.emptyHelp}</p>
  </div>
{:else}
  <TrendCard title={$t.bilans.trends.volume} values={volValues}
             formatValue={(v) => `${$fmt.num(v)} km`} lastLabel={$t.bilans.trends.lastWeek} />
  <TrendCard title={$t.bilans.trends.drift} values={driftValuesPct} invert
             formatValue={(v) => $fmt.pct(v, 1)} lastLabel={$t.bilans.trends.lastRun}
             footnote={$t.bilans.trends.driftNote} />
  <TrendCard title={$t.bilans.trends.easyPace} values={paceValues} invert
             formatValue={$fmt.pace} lastLabel={$t.bilans.trends.lastRun} />
{/if}
