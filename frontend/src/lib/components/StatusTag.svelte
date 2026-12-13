<script lang="ts">
  import { t } from "#lib/i18n/index.ts";
  import type { WorkoutStatus } from "#lib/types.ts";

  export let status: WorkoutStatus;
  /** Also show "planned" (hidden by default: it is the normal state). */
  export let always = false;

  const TONES: Record<WorkoutStatus, string> = {
    done: "ink",
    partial: "",
    skipped: "outline",
    planned: "outline",
  };
</script>

{#if always || status !== "planned"}
  <span class="tag" data-tone={TONES[status]}>{$t.status[status]}</span>
{/if}
