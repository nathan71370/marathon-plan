<!-- The steps of a session. Repeated sets are shown once, with their count. -->
<script lang="ts">
  import { t } from "#lib/i18n/index.ts";
  import type { SimpleStep, Step } from "#lib/types.ts";

  export let steps: Step[];

  function targetText(s: SimpleStep, effort: Record<string, string>): string {
    const target = s.target;
    if (!target) return "";
    if (target.kind === "pace") return `${target.value}/km`;
    if (target.kind === "pace_range") return `${target.min}–${target.max}/km`;
    if (target.kind === "hr_range") return `${target.min}–${target.max} bpm`;
    if (target.kind === "hr_zone") return target.zone;
    if (target.kind === "effort") return effort[target.label] ?? target.label;
    return "";
  }

  function amountText(s: SimpleStep): string {
    if (s.distance_m) return s.distance_m >= 1000 ? `${s.distance_m / 1000} km` : `${s.distance_m} m`;
    if (s.duration_s) return s.duration_s >= 60 ? `${Math.round(s.duration_s / 6) / 10} min` : `${s.duration_s} s`;
    return "";
  }

  function line(s: SimpleStep, effort: Record<string, string>): string {
    return [amountText(s), targetText(s, effort)].filter(Boolean).join(" · ");
  }
</script>

<ol class="steps">
  {#each steps as s, i}
    {#if s.type === "interval_set"}
      <li class="step-set">
        <p>{$t.workout.times(s.reps)}</p>
        {#each s.children as child}
          <div class="step">
            <div>
              <p class="row-title">{$t.workout.step[child.type] ?? child.type}</p>
              <p class="row-sub">{line(child, $t.workout.effort)}</p>
              {#if child.note}<p class="row-sub">{child.note}</p>{/if}
            </div>
          </div>
        {/each}
      </li>
    {:else}
      <li class="step">
        <span class="step-n">{i + 1}</span>
        <div>
          <p class="row-title">{$t.workout.step[s.type] ?? s.type}</p>
          <p class="row-sub">{line(s, $t.workout.effort)}</p>
          {#if s.note}<p class="row-sub">{s.note}</p>{/if}
        </div>
      </li>
    {/if}
  {/each}
</ol>
