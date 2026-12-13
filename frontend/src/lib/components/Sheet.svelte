<!-- Inkrr's side sheet: details and longer tasks slide in from the right. -->
<script lang="ts">
  import { createEventDispatcher } from "svelte";
  import { X } from "@lucide/svelte";
  import { t } from "#lib/i18n/index.ts";
  import { overlay } from "#lib/overlays.ts";

  export let open = false;
  /** Accessible name; also shown as the heading unless `bare` is set. */
  export let title = "";
  export let subtitle = "";
  /** The content brings its own heading. */
  export let bare = false;

  const dispatch = createEventDispatcher<{ close: void }>();

  function close() {
    open = false;
    dispatch("close");
  }
</script>

{#if open}
  <div class="sheet-wrap">
    <button type="button" class="sheet-scrim" aria-label={$t.common.close} tabindex="-1" on:click={close}></button>
    <div class="sheet" role="dialog" aria-modal="true" aria-label={title} tabindex="-1" use:overlay={close}>
      <button type="button" class="sheet-close" aria-label={$t.common.close} on:click={close}>
        <X size={18} />
      </button>
      {#if title && !bare}
        <div class="sheet-head">
          <h2>{title}</h2>
          {#if subtitle}<p class="muted">{subtitle}</p>{/if}
        </div>
      {/if}
      <slot />
    </div>
  </div>
{/if}
