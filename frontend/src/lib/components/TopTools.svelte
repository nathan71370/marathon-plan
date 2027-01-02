<!-- Inkrr's round header buttons, always side by side: the home link when the
     server has an address for it, then language and theme.
     Inkrr fills them in (text, drawing, translated labels); the static labels
     below only cover the instant before it does. -->
<script lang="ts">
  import { lang } from "#lib/i18n/index.ts";
  import { homeLink, langToggle, themeToggle } from "#lib/inkrr.ts";
  import { homeHref } from "#lib/stores/home.ts";

  /** Shows the home link (signed-in screens only). */
  export let home = false;
</script>

<div class="top-tools">
  {#if home && $homeHref}
    <a class="home-link" href={$homeHref} aria-label="Home" use:homeLink></a>
  {/if}
  <button type="button" class="lang-toggle" aria-label="Language" use:langToggle></button>
  <button type="button" class="theme-toggle" aria-label="Theme" use:themeToggle={$lang}></button>
</div>
