<!-- Login: a one-screen page. Name top left, round tools top right, centred column. -->
<script lang="ts">
  import { goto } from "$app/navigation";
  import { api } from "#lib/api.ts";
  import { t } from "#lib/i18n/index.ts";
  import TopTools from "#lib/components/TopTools.svelte";

  let token = "";
  let loading = false;
  let error = "";

  async function submit() {
    loading = true;
    error = "";
    try {
      await api.adminLogin(token);
      goto("/today");
    } catch {
      error = $t.admin.invalid;
    } finally {
      loading = false;
    }
  }
</script>

<svelte:head><title>Marathon</title></svelte:head>

<div class="solo">
  <header class="top">
    <span class="wordmark">Marathon</span>
    <TopTools />
  </header>
  <form class="solo-body form" on:submit|preventDefault={submit}>
    <p class="muted">{$t.admin.intro}</p>
    <label>
      <span>{$t.admin.token}</span>
      <!-- svelte-ignore a11y_autofocus -->
      <input class="field" type="password" bind:value={token} autocomplete="current-password" autofocus required />
    </label>
    {#if error}<p class="form-error" role="alert">{error}</p>{/if}
    <button type="submit" class="btn" disabled={loading || !token}>
      {loading ? "…" : $t.admin.submit}
    </button>
  </form>
</div>
