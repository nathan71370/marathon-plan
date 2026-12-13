<!-- The app's one coloured element: days left before the race, on Inkrr's
     tilted yellow sticker. -->
<script lang="ts">
  import { t } from "#lib/i18n/index.ts";

  export let days: number;
</script>

{#if days >= 0}
  <span class="sticker" title={days === 0 ? $t.countdown.raceDay : $t.countdown.label(days)}>
    {days === 0 ? $t.countdown.raceDay : $t.countdown.tag(days)}
  </span>
{/if}
