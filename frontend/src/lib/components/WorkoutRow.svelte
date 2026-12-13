<!-- One planned session in a list. Opens the session as a side sheet. -->
<script lang="ts">
  import { ChevronRight } from "@lucide/svelte";
  import { fmt, kindLabel, t } from "#lib/i18n/index.ts";
  import { openDetail } from "#lib/detail.ts";
  import { todayIso } from "#lib/utils/format.ts";
  import StatusTag from "./StatusTag.svelte";
  import type { Workout } from "#lib/types.ts";

  export let workout: Workout;

  $: isToday = workout.date === todayIso();
</script>

{#if workout.kind === "rest"}
  <div class="row row-dashed" aria-current={isToday ? "date" : undefined}>
    <span class="row-day">{$fmt.date(workout.date, "weekdayDay")}</span>
    <span class="row-main">{$t.common.rest}</span>
  </div>
{:else}
  <a class="row" href="/workout/{workout.id}" aria-current={isToday ? "date" : undefined}
     on:click={(e) => openDetail(e, "workout")}>
    <span class="row-day">{$fmt.date(workout.date, "weekdayDay")}</span>
    <span class="row-main">
      <span class="row-title">{$kindLabel(workout.kind)}</span>
    </span>
    <span class="row-end">
      <StatusTag status={workout.status} />
      <span class="num">{$fmt.km(workout.distance_km)}</span>
      <ChevronRight size={16} />
    </span>
  </a>
{/if}
