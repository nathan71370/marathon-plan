<script lang="ts">
  import { t } from "#lib/i18n/index.ts";
  import Sparkline from "./Sparkline.svelte";

  export let title: string;
  export let values: number[];
  export let formatValue: (v: number) => string;
  /** What the last value is ("last week", "last run"). */
  export let lastLabel = "";
  export let invert = false;
  export let footnote = "";

  $: last = values.length > 0 ? values[values.length - 1] : null;
  $: hasGraph = values.length >= 3;
</script>

<section class="surface-block stack-sm">
  <div class="split">
    <h3 style="margin: 0;">{title}</h3>
    <span class="figure" style="font-size: 20px;">
      {last === null ? "—" : formatValue(last)}
      {#if last !== null && lastLabel}<small>{lastLabel}</small>{/if}
    </span>
  </div>
  {#if hasGraph}
    <Sparkline {values} {invert} ariaLabel={title} />
  {:else}
    <p class="hint">{$t.bilans.trends.needMore}</p>
  {/if}
  {#if footnote}
    <p class="hint">{footnote}</p>
  {/if}
</section>
