<script lang="ts">
  import { onMount } from "svelte";
  import { errText, t } from "#lib/i18n/index.ts";
  import { notifications } from "#lib/stores/notifications.ts";

  let loading = false;
  let testMsg = "";
  let testOk = false;
  let error = "";

  onMount(() => notifications.refresh());

  $: state = $notifications;
  $: canToggle = state.supported && state.standalone && state.permission !== "denied";
  $: toggleDisabled = !canToggle || loading;

  async function onToggleSub() {
    error = "";
    loading = true;
    try {
      if (state.subscribed) await notifications.disable();
      else await notifications.enable();
    } catch (e) {
      const code = (e as Error).message;
      error =
        code === "permission-denied" ? $t.notifications.errPermission :
        code === "push-not-supported" ? $t.notifications.errUnsupported :
        $errText(e);
    } finally {
      loading = false;
    }
  }

  async function onSaveTime(ev: Event) {
    if (!state.config) return;
    const time = (ev.target as HTMLInputElement).value;
    if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(time)) return;
    await notifications.saveConfig({ ...state.config, time_hhmm: time });
  }

  async function toggleDay(day: number) {
    if (!state.config) return;
    const days = state.config.days.includes(day)
      ? state.config.days.filter((d) => d !== day)
      : [...state.config.days, day].sort();
    await notifications.saveConfig({ ...state.config, days });
  }

  async function sendTest() {
    testMsg = "";
    try {
      const r = await notifications.sendTest();
      testOk = r.sent > 0;
      testMsg =
        r.sent > 0 ? $t.notifications.testSent(r.sent) :
        r.subscription_count === 0 ? $t.notifications.testNoSub :
        $t.notifications.testFailed(r.subscription_count);
    } catch (e) {
      testOk = false;
      testMsg = $errText(e);
    }
    setTimeout(() => (testMsg = ""), 5000);
  }
</script>

<div class="surface-block stack">
  {#if !state.supported}
    <p class="note">{$t.notifications.unsupported}</p>
  {:else if !state.standalone}
    <p class="note">{$t.notifications.install}</p>
  {:else if state.permission === "denied"}
    <p class="note danger">{$t.notifications.denied}</p>
  {/if}

  <div class="split">
    <div>
      <p class="row-title">{$t.notifications.daily}</p>
      <p class="hint">{state.subscribed ? $t.notifications.on : $t.notifications.off}</p>
    </div>
    <button type="button" class="btn" class:btn-quiet={state.subscribed} on:click={onToggleSub}
            disabled={toggleDisabled} aria-pressed={state.subscribed}>
      {loading ? "…" : state.subscribed ? $t.notifications.disable : $t.notifications.enable}
    </button>
  </div>

  {#if error}<p class="form-error" role="alert">{error}</p>{/if}

  {#if state.subscribed && state.config}
    <hr class="divider" />
    <label class="split">
      <span class="eyebrow">{$t.notifications.time}</span>
      <input class="field field-time" type="time" value={state.config.time_hhmm} on:change={onSaveTime} />
    </label>

    <div class="stack-sm">
      <p class="eyebrow">{$t.notifications.days}</p>
      <div class="days">
        {#each $t.notifications.dayLabels as label, idx}
          {@const day = idx + 1}
          <button type="button" class="chip" aria-pressed={state.config.days.includes(day)}
                  aria-label={$t.notifications.dayNames[idx]} on:click={() => toggleDay(day)}>
            {label}
          </button>
        {/each}
      </div>
    </div>

    <button type="button" class="btn btn-quiet" on:click={sendTest}>{$t.notifications.test}</button>
    {#if testMsg}
      <p class={testOk ? "ok" : "form-error"} role="status">{testMsg}</p>
    {/if}
  {/if}
</div>
