<script lang="ts">
  import { createEventDispatcher, onDestroy } from "svelte";
  import { api } from "#lib/api.ts";
  import { errText, t } from "#lib/i18n/index.ts";
  import Dialog from "./Dialog.svelte";
  import type { GarminAuthState } from "#lib/types.ts";

  export let open = false;
  const dispatch = createEventDispatcher<{ loggedIn: { name: string }; closed: void }>();

  let email = "";
  let password = "";
  let mfaCode = "";
  let state: GarminAuthState = "idle";
  let displayName: string | null = null;
  let error: string | null = null;
  let pollHandle: ReturnType<typeof setInterval> | null = null;

  function stopPolling() {
    if (pollHandle) clearInterval(pollHandle);
    pollHandle = null;
  }

  onDestroy(stopPolling);

  function close() {
    stopPolling();
    email = password = mfaCode = "";
    state = "idle"; error = null; displayName = null;
    open = false;
    dispatch("closed");
  }

  async function poll() {
    try {
      const s = await api.getGarminAuthState();
      state = s.state;
      displayName = s.garmin_display_name ?? null;
      error = s.error ?? null;
      if (s.state === "ok") {
        stopPolling();
        dispatch("loggedIn", { name: s.garmin_display_name ?? "Garmin" });
        setTimeout(close, 1200);
      } else if (s.state === "error") {
        stopPolling();
      }
    } catch {
      // silent; next tick retries
    }
  }

  async function submitCredentials() {
    error = null;
    if (!email || !password) { error = $t.garminLogin.required; return; }
    state = "logging_in";
    try {
      await api.postGarminCredentials(email, password);
      stopPolling();
      pollHandle = setInterval(poll, 1500);
      poll();
    } catch (e) {
      error = $errText(e);
      state = "error";
    }
  }

  async function submitMfa() {
    if (!/^\d{4,8}$/.test(mfaCode)) { error = $t.garminLogin.mfaInvalid; return; }
    try {
      await api.postGarminMfa(mfaCode);
      state = "logging_in";
    } catch (e) {
      error = $errText(e);
    }
  }
</script>

<Dialog {open} title={$t.garminLogin.title} on:close={close}>
  {#if state === "idle" || state === "error"}
    <form class="form" on:submit|preventDefault={submitCredentials}>
      <label>
        <span>{$t.garminLogin.email}</span>
        <input class="field" type="email" bind:value={email} autocomplete="email" />
      </label>
      <label>
        <span>{$t.garminLogin.password}</span>
        <input class="field" type="password" bind:value={password} autocomplete="current-password" />
      </label>
      {#if error}<p class="form-error" role="alert">{error}</p>{/if}
      <button type="submit" class="btn">{$t.garminLogin.submit}</button>
    </form>
  {:else if state === "logging_in"}
    <p class="muted">{$t.garminLogin.connecting}</p>
  {:else if state === "awaiting_mfa"}
    <form class="form" on:submit|preventDefault={submitMfa}>
      <p>{$t.garminLogin.mfaHelp}</p>
      <label>
        <span>{$t.garminLogin.mfaLabel}</span>
        <input class="field num" type="text" inputmode="numeric" maxlength="8" autocomplete="one-time-code"
               bind:value={mfaCode} style="text-align: center; letter-spacing: 0.3em; font-size: 18px;" />
      </label>
      {#if error}<p class="form-error" role="alert">{error}</p>{/if}
      <button type="submit" class="btn">{$t.garminLogin.mfaSubmit}</button>
    </form>
  {:else if state === "ok"}
    <p class="ok">{$t.garminLogin.connected(displayName)}</p>
  {/if}
  <button type="button" class="btn btn-quiet" on:click={close}>{$t.common.close}</button>
</Dialog>
