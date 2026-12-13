<!-- Inkrr's two round header buttons, always side by side, language first.
     Inkrr fills them in (text, drawing, translated labels); the static labels
     below only cover the instant before it does. -->
<script lang="ts">
  import { lang } from "#lib/i18n/index.ts";
  import { langToggle, themeToggle } from "#lib/inkrr.ts";
</script>

<div class="top-tools">
  <button type="button" class="lang-toggle" aria-label="Language" use:langToggle></button>
  <button type="button" class="theme-toggle" aria-label="Theme" use:themeToggle={$lang}></button>
</div>
