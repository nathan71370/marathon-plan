<script lang="ts">
  import { sparklinePath } from "#lib/utils/sparkline.ts";

  export let values: number[];
  export let width = 240;
  export let height = 48;
  export let invert = false;
  export let strokeWidth = 2;
  export let ariaLabel = "";

  $: d = sparklinePath(values, width, height, { invert });
</script>

<svg role="img" aria-label={ariaLabel} viewBox="0 -3 {width} {height + 6}" preserveAspectRatio="none"
     style="display: block; width: 100%; height: {height}px; color: var(--ink); overflow: visible;">
  {#if d}
    <path {d} fill="none" stroke="currentColor" stroke-width={strokeWidth} stroke-linecap="round"
          stroke-linejoin="round" vector-effect="non-scaling-stroke" />
  {/if}
</svg>
