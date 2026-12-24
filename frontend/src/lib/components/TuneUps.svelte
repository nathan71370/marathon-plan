<!-- Tune-up races of the plan: add a 10 km or a half on a day of the plan,
     type the time run, take it out again. -->
<script lang="ts">
  import { createEventDispatcher, onMount } from "svelte";
  import { Flag, Plus, Trash2 } from "@lucide/svelte";
  import { api } from "#lib/api.ts";
  import { errText, fmt, lang, t } from "#lib/i18n/index.ts";
  import { dateField } from "#lib/inkrr.ts";
  import { clock } from "#lib/splits.ts";
  import { todayIso } from "#lib/utils/format.ts";
  import { TUNEUP_DISTANCES, lastTuneUpDay, tuneUpKm, type TuneUpChoice } from "#lib/tuneup.ts";
  import Dialog from "./Dialog.svelte";
  import Sheet from "./Sheet.svelte";
  import TimeInput from "./TimeInput.svelte";
  import type { TuneUp } from "#lib/types.ts";

  /** Day of the goal race: a tune-up race is at least two weeks before it. */
  export let raceDate: string;
  /** Distance of the goal race, when known: a tune-up race is shorter. */
  export let raceKm: number | null = null;

  const dispatch = createEventDispatcher<{ changed: void }>();
  const today = todayIso();
  $: latest = lastTuneUpDay(raceDate);
  $: choices = TUNEUP_DISTANCES.filter((d) => raceKm == null || d.km < raceKm - 0.5);

  let list: TuneUp[] = [];
  let busy = false;
  let error = "";

  async function load() {
    try { list = await api.listTuneUps(); } catch { /* the section is optional */ }
  }
  onMount(load);

  async function run(action: () => Promise<unknown>, done: () => void) {
    busy = true;
    error = "";
    try {
      await action();
      done();
      await load();
      dispatch("changed");
    } catch (e) {
      error = $errText(e);
    } finally {
      busy = false;
    }
  }

  // ---- add ----
  let addOpen = false;
  let choice: TuneUpChoice = "10k";
  let customKm: number | null = null;
  let day = "";
  function openAdd() {
    choice = choices[0]?.id ?? "other";
    customKm = null;
    day = "";
    error = "";
    addOpen = true;
  }
  $: km = tuneUpKm(choice, customKm);
  $: kmValid = km != null && km >= 3 && km <= 50 && (raceKm == null || km < raceKm - 0.5);
  const add = () => run(() => api.addTuneUp({ date: day, distance_km: km!, lang: $lang }), () => (addOpen = false));

  // ---- result ----
  let resultFor: TuneUp | null = null;
  let resultOpen = false;
  let seconds: number | null = null;
  function openResult(item: TuneUp) {
    resultFor = item;
    seconds = item.result_source === "manual" ? item.result_s : null;
    error = "";
    resultOpen = true;
  }
  $: secondsValid = seconds != null && seconds > 300 && seconds <= 36000;
  const saveResult = () => run(() => api.setTuneUpResult(resultFor!.id, seconds), () => (resultOpen = false));
  const clearResult = () => run(() => api.setTuneUpResult(resultFor!.id, null), () => (resultOpen = false));

  // ---- remove ----
  let removeFor: TuneUp | null = null;
  let removeOpen = false;
  function openRemove(item: TuneUp) {
    removeFor = item;
    error = "";
    removeOpen = true;
  }
  const remove = () => run(() => api.removeTuneUp(removeFor!.id), () => (removeOpen = false));

  const title = (item: TuneUp) => `${$t.tuneup.name} · ${$fmt.km(item.distance_km)}`;
</script>

<section>
  <div class="section-head">
    <h2 class="section-title">{$t.tuneup.title}</h2>
    {#if latest >= today}
      <button type="button" class="btn btn-quiet btn-sm" on:click={openAdd}><Plus size={15} /> {$t.tuneup.add}</button>
    {/if}
  </div>
  {#if list.length === 0}
    <p class="hint">{$t.tuneup.help}</p>
  {:else}
    <div class="rows">
      {#each list as item (item.id)}
        <div class="row tuneup-row">
          <span class="tuneup-icon"><Flag size={16} /></span>
          <span class="row-main">
            <a class="row-title" href="/plan/week/{item.week_number}">{title(item)}</a>
            <span class="row-sub">
              {$fmt.date(item.date, "long")} · {$t.common.week(item.week_number)}
              {#if item.result_s == null && item.target_s != null}
                · {$t.tuneup.target(clock(item.target_s), item.target_pace ?? "")}
              {/if}
            </span>
          </span>
          <span class="row-end">
            {#if item.result_s != null}
              <button type="button" class="tag tuneup-result num" data-tone="ink" title={$t.tuneup.editResult}
                      on:click={() => openResult(item)}>{clock(item.result_s)}</button>
            {:else if item.date <= today}
              <button type="button" class="btn btn-sm" on:click={() => openResult(item)}>{$t.tuneup.enterResult}</button>
            {/if}
            {#if item.removable}
              <button type="button" class="back" aria-label={$t.tuneup.remove} title={$t.tuneup.remove}
                      on:click={() => openRemove(item)}><Trash2 size={16} /></button>
            {/if}
          </span>
        </div>
      {/each}
    </div>
  {/if}
</section>

<Sheet bind:open={addOpen} title={$t.tuneup.addTitle} subtitle={$t.tuneup.addHelp}>
  <div class="form stack">
    <div class="stack-sm">
      <span class="form-label">{$t.tuneup.distance}</span>
      <div class="seg" role="group" aria-label={$t.tuneup.distance}>
        {#each choices as d (d.id)}
          <button type="button" aria-pressed={choice === d.id} on:click={() => (choice = d.id)}>
            {d.id === "half" ? $t.tuneup.half : $fmt.km(d.km).replace(/[.,]0 /, " ")}
          </button>
        {/each}
        <button type="button" aria-pressed={choice === "other"} on:click={() => (choice = "other")}>{$t.tuneup.other}</button>
      </div>
      {#if choice === "other"}
        <label class="fuel-every">
          <span>{$t.tuneup.customKm}</span>
          <input class="field field-sm num" type="number" inputmode="decimal" min="3" max="50" step="0.1"
                 aria-invalid={customKm != null && !kmValid} value={customKm ?? ""}
                 on:input={(e) => (customKm = e.currentTarget.value === "" ? null : Number(e.currentTarget.value))} />
        </label>
      {/if}
    </div>
    <div class="stack-sm">
      <span class="form-label">{$t.tuneup.date}</span>
      <span class="date-field" use:dateField={{ value: day, lang: $lang, min: today, max: latest, required: true, onChange: (iso) => (day = iso) }}><input class="field" type="text" aria-label={$t.tuneup.date} /></span>
      <span class="hint">{$t.tuneup.dateHelp($fmt.date(latest, "long"))}</span>
    </div>
    {#if error}<p class="form-error" role="alert">{error}</p>{/if}
    <button type="button" class="btn" disabled={busy || !day || !kmValid} on:click={add}>
      {busy ? $t.common.saving : $t.tuneup.confirm}
    </button>
  </div>
</Sheet>

<Dialog bind:open={resultOpen} title={$t.tuneup.resultTitle}>
  {#if resultFor}
    <div class="stack">
      <p class="muted">{title(resultFor)} · {$fmt.date(resultFor.date, "long")}</p>
      {#if resultFor.result_source === "run" && resultFor.result_s != null}
        <p class="hint">{$t.tuneup.fromRun(clock(resultFor.result_s))}</p>
      {/if}
      <TimeInput bind:seconds invalid={seconds != null && !secondsValid} />
      <p class="hint">{$t.tuneup.resultHelp}</p>
      {#if error}<p class="form-error" role="alert">{error}</p>{/if}
      <div class="actions">
        <button type="button" class="btn" disabled={busy || !secondsValid} on:click={saveResult}>{$t.common.save}</button>
        {#if resultFor.result_source === "manual"}
          <button type="button" class="btn btn-quiet btn-danger" disabled={busy} on:click={clearResult}>{$t.tuneup.clearResult}</button>
        {:else}
          <button type="button" class="btn btn-quiet" disabled={busy} on:click={() => (resultOpen = false)}>{$t.common.cancel}</button>
        {/if}
      </div>
    </div>
  {/if}
</Dialog>

<Dialog bind:open={removeOpen} title={$t.tuneup.removeTitle}>
  {#if removeFor}
    <div class="stack">
      <p class="muted">{$t.tuneup.removeHelp}</p>
      {#if error}<p class="form-error" role="alert">{error}</p>{/if}
      <div class="actions">
        <button type="button" class="btn btn-danger" disabled={busy} on:click={remove}>{$t.tuneup.remove}</button>
        <button type="button" class="btn btn-quiet" disabled={busy} on:click={() => (removeOpen = false)}>{$t.common.cancel}</button>
      </div>
    </div>
  {/if}
</Dialog>
