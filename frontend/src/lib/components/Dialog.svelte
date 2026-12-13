<!-- Inkrr's small centred dialog: short forms and pickers. -->
<script lang="ts">
  import { createEventDispatcher } from "svelte";
  import { t } from "#lib/i18n/index.ts";
  import { overlay } from "#lib/overlays.ts";

  export let open = false;
  export let title = "";

  const dispatch = createEventDispatcher<{ close: void }>();

  function close() {
    open = false;
    dispatch("close");
  }
</script>

{#if open}
  <div class="pop-wrap">
    <button type="button" class="sheet-scrim" aria-label={$t.common.close} tabindex="-1" on:click={close}></button>
    <div class="pop" role="dialog" aria-modal="true" aria-label={title} tabindex="-1" use:overlay={close}>
      {#if title}<h2>{title}</h2>{/if}
      <slot />
    </div>
  </div>
{/if}
