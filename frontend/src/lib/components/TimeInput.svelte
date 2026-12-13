<!-- A duration typed as hours, minutes, seconds. Binds a number of seconds
     (null while the three fields are empty). -->
<script lang="ts">
  import { t } from "#lib/i18n/index.ts";
  import { splitTime } from "#lib/wizard.ts";

  export let seconds: number | null = null;
  export let invalid = false;

  let h = "";
  let m = "";
  let s = "";

  const toSeconds = (hh: string, mm: string, ss: string): number | null => {
    if (hh === "" && mm === "" && ss === "") return null;
    const n = (v: string) => Math.max(0, Math.floor(Number(v) || 0));
    return n(hh) * 3600 + n(mm) * 60 + n(ss);
  };

  // The value changed from outside (restored form): show it.
  $: if (seconds !== toSeconds(h, m, s)) {
    const parts = splitTime(seconds);
    h = parts && parts.h > 0 ? String(parts.h) : "";
    m = parts ? String(parts.m) : "";
    s = parts && parts.s > 0 ? String(parts.s) : "";
  }

  // Read from the event rather than through bind:value, so the field and the
  // total always change together.
  function onInput(part: "h" | "m" | "s", e: Event) {
    const value = (e.currentTarget as HTMLInputElement).value.replace(/\D/g, "");
    if (part === "h") h = value;
    else if (part === "m") m = value;
    else s = value;
    seconds = toSeconds(h, m, s);
  }
</script>

<div class="time-input" data-invalid={invalid}>
  <label>
    <input class="field num" type="text" inputmode="numeric" maxlength="2" placeholder="0"
           aria-label={$t.wizard.time.hours} value={h} on:input={(e) => onInput("h", e)} />
    <span>{$t.wizard.time.h}</span>
  </label>
  <label>
    <input class="field num" type="text" inputmode="numeric" maxlength="2" placeholder="00"
           aria-label={$t.wizard.time.minutes} value={m} on:input={(e) => onInput("m", e)} />
    <span>{$t.wizard.time.m}</span>
  </label>
  <label>
    <input class="field num" type="text" inputmode="numeric" maxlength="2" placeholder="00"
           aria-label={$t.wizard.time.seconds} value={s} on:input={(e) => onInput("s", e)} />
    <span>{$t.wizard.time.s}</span>
  </label>
</div>
