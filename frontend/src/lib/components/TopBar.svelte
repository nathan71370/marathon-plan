<!-- Page header: title, anything the page adds (pill, countdown), then Inkrr's
     round buttons (home link if any, language, theme). -->
<script lang="ts">
  import { ChevronLeft } from "@lucide/svelte";
  import { t } from "#lib/i18n/index.ts";
  import TopTools from "./TopTools.svelte";

  export let title: string;
  /** Shows a round back button leading to this URL. */
  export let back: string | null = null;
  export let backLabel = "";
  /** Keeps a long title on one line on phones (smaller, cut with an ellipsis). */
  export let compact = false;
</script>

<svelte:head><title>{title} · Marathon</title></svelte:head>

<header class="top" class:top-compact={compact}>
  {#if back}
    <a class="back" href={back} aria-label={backLabel || $t.common.back} title={backLabel || $t.common.back}>
      <ChevronLeft size={20} />
    </a>
  {/if}
  <h1>{title}</h1>
  <slot />
  <TopTools home />
</header>
