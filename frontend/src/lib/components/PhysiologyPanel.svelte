<script lang="ts">
  import { onMount } from "svelte";
  import { api } from "#lib/api.ts";
  import { errText, t } from "#lib/i18n/index.ts";
  import type { Physiology } from "#lib/types.ts";

  let loaded = false;
  let saving = false;
  let rebucketing = false;
  let message = "";
  let error = "";
  let phys: Physiology | null = null;
  let initial = "";

  const ORDER = ["z1", "z2", "z3", "z4", "z5"] as const;
  type ZKey = typeof ORDER[number];

  onMount(async () => {
    try {
      phys = await api.getPhysiology();
      initial = JSON.stringify(phys);
    } catch {
      phys = null;
    } finally {
      loaded = true;
    }
  });

  /** A zone ends where the next one starts. */
  function setUpper(key: ZKey, v: number) {
    if (!phys) return;
    phys.zones[key].bpm[1] = v;
    const idx = ORDER.indexOf(key);
    if (idx < ORDER.length - 1) {
      phys.zones[ORDER[idx + 1]].bpm[0] = v;
    }
    phys = phys;
  }

  $: dirty = phys !== null && JSON.stringify(phys) !== initial;

  async function save() {
    if (!phys) return;
    saving = true;
    error = "";
    message = "";
    try {
      await api.putPhysiology(phys);
      initial = JSON.stringify(phys);
      message = $t.physiology.saved;
    } catch (e) {
      error = $errText(e);
    } finally {
      saving = false;
    }
  }

  async function rebucket() {
    rebucketing = true;
    error = "";
    try {
      const r = await api.rebucketZones();
      message = $t.physiology.rebucketed(r.updated);
    } catch (e) {
      error = $errText(e);
    } finally {
      rebucketing = false;
    }
  }
</script>

<div class="surface-block">
  {#if !loaded}
    <p class="muted">{$t.common.loading}</p>
  {:else if !phys}
    <p class="muted">{$t.physiology.notFound}</p>
  {:else}
    <form class="form" on:submit|preventDefault={save}>
      <div class="form-row">
        <label>
          <span>{$t.physiology.hrMax}</span>
          <input class="field num" type="number" min="120" max="230" bind:value={phys.fc_max} />
        </label>
        <label>
          <span>{$t.physiology.vma}</span>
          <input class="field num" type="number" step="0.1" min="5" max="30" bind:value={phys.vma_kmh} />
        </label>
      </div>

      <fieldset>
        <legend>{$t.physiology.zones}</legend>
        <div class="stack-sm" style="margin-top: 6px;">
          {#each ORDER as z}
            <div class="flex items-center gap-2">
              <span class="eyebrow" style="width: 26px;">{z.toUpperCase()}</span>
              <input class="field field-sm num" type="number" value={phys.zones[z].bpm[0]} disabled
                     aria-label="{z.toUpperCase()} min" />
              <span class="muted">–</span>
              <input class="field field-sm num" type="number" min={phys.zones[z].bpm[0]} max={phys.fc_max}
                     value={phys.zones[z].bpm[1]} aria-label="{z.toUpperCase()} max"
                     on:input={(e) => setUpper(z, +e.currentTarget.value)} />
              <span class="hint">bpm</span>
            </div>
          {/each}
        </div>
      </fieldset>

      {#if message}<p class="ok" role="status">{message}</p>{/if}
      {#if error}<p class="form-error" role="alert">{error}</p>{/if}

      <div class="actions">
        <button type="submit" class="btn" disabled={!dirty || saving}>
          {saving ? $t.common.saving : $t.common.save}
        </button>
        <button type="button" class="btn btn-quiet" on:click={rebucket} disabled={rebucketing}>
          {rebucketing ? $t.physiology.rebucketing : $t.physiology.rebucket}
        </button>
      </div>
    </form>
  {/if}
</div>
