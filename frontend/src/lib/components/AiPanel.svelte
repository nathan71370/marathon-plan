<!-- The user's own key for an AI service (used to recalculate the plan). The
     server stores it encrypted and only ever sends back its last 4 characters. -->
<script lang="ts">
  import { onMount } from "svelte";
  import { api } from "#lib/api.ts";
  import { errText, t } from "#lib/i18n/index.ts";
  import { toast } from "#lib/stores/toast.ts";
  import type { AiProvider, AiSettings } from "#lib/types.ts";

  let settings: AiSettings | null = null;
  let loaded = false;
  let apiKey = "";
  let model = "";
  let baseUrl = "";
  let busy: "" | "save" | "test" | "delete" = "";
  let error = "";
  let message = "";

  function adopt(s: AiSettings) {
    settings = s;
    apiKey = "";
    model = s.model ?? "";
    baseUrl = s.base_url ?? "";
  }

  onMount(async () => {
    try {
      adopt(await api.getAiSettings());
    } catch {
      settings = null;
    } finally {
      loaded = true;
    }
  });

  /** An Anthropic key starts with sk-ant-; anything else is OpenAI-compatible. */
  $: provider = ((): AiProvider => {
    const typed = apiKey.trim();
    if (typed) return typed.startsWith("sk-ant-") ? "anthropic" : "openai";
    return settings?.provider ?? "anthropic";
  })();
  $: defaults = settings?.defaults?.[provider] ?? null;
  $: dirty = settings !== null && (
    apiKey.trim() !== "" ||
    model.trim() !== (settings.model ?? "") ||
    baseUrl.trim() !== (settings.base_url ?? "")
  );

  async function run(what: typeof busy, action: () => Promise<void>) {
    busy = what;
    error = "";
    message = "";
    try {
      await action();
    } catch (e) {
      error = $errText(e);
    } finally {
      busy = "";
    }
  }

  const save = () =>
    run("save", async () => {
      const typed = apiKey.trim();
      if (!settings?.configured && !typed) {
        error = $t.ai.needKey;
        return;
      }
      adopt(await api.putAiSettings({
        ...(typed ? { api_key: typed } : {}),
        model: model.trim() || null,
        base_url: baseUrl.trim() || null,
      }));
      toast.show(typed ? $t.ai.savedToast : $t.ai.settingsSaved);
    });

  const test = () =>
    run("test", async () => {
      await api.testAiSettings();
      message = $t.ai.testOk;
    });

  const remove = () =>
    run("delete", async () => {
      if (!confirm($t.ai.removeConfirm)) return;
      await api.deleteAiSettings();
      adopt(await api.getAiSettings());
      toast.show($t.ai.removed);
    });
</script>

<div class="surface-block">
  {#if !loaded}
    <p class="muted">{$t.common.loading}</p>
  {:else if !settings}
    <p class="muted">{$t.errors.generic}</p>
  {:else}
    <form class="form" on:submit|preventDefault={save}>
      <p class="hint">{$t.ai.intro}</p>

      <div>
        <p class="row-title">{settings.configured ? $t.ai.saved(settings.key_hint) : $t.ai.none}</p>
        {#if settings.configured && settings.provider}
          <p class="hint">{$t.ai.provider[settings.provider]}</p>
        {/if}
      </div>

      <label>
        <span>{$t.ai.key}</span>
        <input class="field" type="password" bind:value={apiKey} autocomplete="off" spellcheck="false"
               placeholder={settings.configured ? $t.ai.keyKeep : $t.ai.keyPlaceholder} />
        <span class="hint" style="font-weight: 400;">{$t.ai.keyHelp}</span>
      </label>

      <details class="advanced" open={Boolean(settings.model || settings.base_url)}>
        <summary>{$t.ai.advanced}</summary>
        <div class="form">
          <label>
            <span>{$t.ai.model}</span>
            <input class="field" type="text" bind:value={model} autocomplete="off" spellcheck="false"
                   placeholder={defaults?.model ?? ""} />
          </label>
          <label>
            <span>{$t.ai.baseUrl}</span>
            <input class="field" type="url" bind:value={baseUrl} autocomplete="off" spellcheck="false"
                   placeholder={defaults?.base_url ?? ""} />
          </label>
        </div>
      </details>

      {#if message}<p class="ok" role="status">{message}</p>{/if}
      {#if error}<p class="form-error" role="alert">{error}</p>{/if}

      <div class="actions">
        <button type="submit" class="btn" disabled={!dirty || busy !== ""}>
          {busy === "save" ? $t.common.saving : $t.common.save}
        </button>
        {#if settings.configured}
          <button type="button" class="btn btn-quiet" on:click={test} disabled={busy !== "" || dirty}>
            {busy === "test" ? $t.ai.testing : $t.ai.test}
          </button>
          <button type="button" class="btn btn-quiet btn-danger" on:click={remove} disabled={busy !== ""}>
            {$t.ai.remove}
          </button>
        {/if}
      </div>
    </form>
  {/if}
</div>
