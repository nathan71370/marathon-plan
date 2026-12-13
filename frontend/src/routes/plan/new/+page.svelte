<script lang="ts">
  import { onMount, tick } from "svelte";
  import { goto } from "$app/navigation";
  import { Download } from "@lucide/svelte";
  import { ApiError, api, errorCode } from "#lib/api.ts";
  import { errText, fmt, lang, t } from "#lib/i18n/index.ts";
  import { dateField } from "#lib/inkrr.ts";
  import { planStore } from "#lib/stores/plan.ts";
  import { todayStore } from "#lib/stores/today.ts";
  import { toast } from "#lib/stores/toast.ts";
  import {
    STEPS, clearSaved, distanceKm, earliestRaceDate, emptyForm, firstInvalidStep, goalPaceS,
    loadSaved, save, stepErrors, toRequest, toggleDay, withDefaults,
    type DistanceChoice, type FieldErrors, type WizardForm,
  } from "#lib/wizard.ts";
  import Dialog from "#lib/components/Dialog.svelte";
  import PlanPreview from "#lib/components/PlanPreview.svelte";
  import TimeInput from "#lib/components/TimeInput.svelte";
  import TopBar from "#lib/components/TopBar.svelte";
  import type { PlanDraft } from "#lib/types.ts";

  const DAYS = [1, 2, 3, 4, 5, 6, 7];
  const earliest = earliestRaceDate();

  let form: WizardForm = emptyForm();
  let step = 1;
  let ready = false;
  let hasPlan = false;
  /** Errors are shown once the runner has tried to leave the step. */
  let tried = false;
  /** Server-side refusals, shown on the step they belong to. */
  let serverError: { step: number; text: string } | null = null;

  let draft: PlanDraft | null = null;
  let previewing = false;
  let previewError = "";
  let previewKey = "";

  let creating = false;
  let replaceOpen = false;

  $: distances = [
    { id: "5k", label: $t.wizard.race.d5k },
    { id: "10k", label: $t.wizard.race.d10k },
    { id: "half", label: $t.wizard.race.half },
    { id: "marathon", label: $t.wizard.race.marathon },
  ] as { id: Exclude<DistanceChoice, "other">; label: string }[];

  $: errors = (tried ? stepErrors(step, form) : {}) as FieldErrors;
  $: errorText = (field: string): string => {
    const key = errors[field];
    return key ? $t.wizard.errors[key] : "";
  };
  $: pace = goalPaceS(form);
  $: if (ready) save(step, form);
  // The preview follows the language: phase names and descriptions come from the server.
  $: if (ready && step === STEPS) loadPreview($lang);

  onMount(async () => {
    const saved = loadSaved();
    if (saved) {
      form = saved.form;
      step = saved.step === STEPS ? (firstInvalidStep(saved.form) ?? STEPS) : saved.step;
    }
    try {
      const defaults = await api.getPlanDefaults();
      hasPlan = defaults.has_plan;
      if (!saved) form = withDefaults(form, defaults);
    } catch {
      // No defaults: the runner fills everything in.
    }
    ready = true;
  });

  async function show(n: number) {
    step = n;
    tried = false;
    await tick();
    window.scrollTo({ top: 0 });
  }

  function next() {
    tried = true;
    if (Object.keys(stepErrors(step, form)).length > 0) return;
    if (serverError?.step === step) serverError = null;
    show(step + 1);
  }

  function back() {
    if (step > 1) show(step - 1);
  }

  /** Puts a refusal of the server on the step where it can be fixed. */
  function place(e: unknown): boolean {
    const code = errorCode(e);
    if (code === "race_too_soon" || code === "race_in_past") {
      const date = e instanceof ApiError ? e.detail.earliest_date : null;
      const text = code === "race_too_soon" && typeof date === "string"
        ? $t.wizard.race.dateHelp($fmt.date(date, "full"))
        : $errText(e);
      serverError = { step: 1, text };
      return true;
    }
    if (code === "bad_days") {
      serverError = { step: 3, text: $errText(e) };
      return true;
    }
    return false;
  }

  async function loadPreview(language: "fr" | "en") {
    const request = toRequest(form, language);
    const key = JSON.stringify(request);
    if (key === previewKey) return;
    previewKey = key;
    previewing = true;
    previewError = "";
    try {
      const result = await api.previewPlan(request);
      if (key !== previewKey) return;
      draft = result;
    } catch (e) {
      if (key !== previewKey) return;
      draft = null;
      previewKey = "";
      if (place(e)) {
        await show(serverError!.step);
      } else {
        previewError = $errText(e);
      }
    } finally {
      if (key === previewKey || previewKey === "") previewing = false;
    }
  }

  function retryPreview() {
    previewKey = "";
    loadPreview($lang);
  }

  async function create(replace: boolean) {
    if (!replace && hasPlan) {
      replaceOpen = true;
      return;
    }
    creating = true;
    try {
      const done = await api.createPlan(toRequest(form, $lang), replace);
      clearSaved();
      ready = false; // stop saving the form: it is done
      replaceOpen = false;
      await Promise.all([planStore.load({ force: true }), todayStore.load()]);
      // The server counts rest days too; the preview's figure is the one the runner saw.
      toast.show($t.wizard.created(done.weeks, draft?.sessions ?? done.workouts));
      await goto("/plan");
    } catch (e) {
      if (errorCode(e) === "plan_exists" && !replace) {
        hasPlan = true;
        replaceOpen = true;
      } else {
        replaceOpen = false;
        if (place(e)) await show(serverError!.step);
        else toast.show($errText(e));
      }
    } finally {
      creating = false;
    }
  }

  const num = (v: unknown): number | null => (v === "" || v == null || Number.isNaN(Number(v)) ? null : Number(v));
</script>

<TopBar title={$t.wizard.title} back="/plan" compact />

<div class="wizard" class:wizard-wide={step === STEPS}>
  <div class="wizard-steps">
    <p class="eyebrow">{$t.wizard.step(step, STEPS)} · {$t.wizard.steps[step - 1]}</p>
    <div class="wizard-bar" aria-hidden="true">
      {#each Array(STEPS) as _, i}<i data-done={i < step}></i>{/each}
    </div>
  </div>

  {#if serverError?.step === step}
    <p class="form-error" role="alert">{serverError.text}</p>
  {/if}

  {#if step === 1}
    <form class="form" novalidate on:submit|preventDefault={next}>
      <label>
        <span>{$t.wizard.race.name}</span>
        <input class="field" type="text" maxlength="80" autocomplete="off" placeholder={$t.wizard.race.namePlaceholder}
               aria-invalid={!!errors.raceName} bind:value={form.raceName} />
        {#if errors.raceName}<span class="field-error">{errorText("raceName")}</span>{/if}
      </label>
      <label>
        <span>{$t.wizard.race.date}</span>
        <span class="date-field" use:dateField={{ value: form.raceDate, lang: $lang, min: earliest, onChange: (iso) => (form.raceDate = iso) }}><input class="field" type="text" /></span>
        {#if errors.raceDate}<span class="field-error">{errorText("raceDate")}</span>
        {:else}<span class="hint">{$t.wizard.race.dateHelp($fmt.date(earliest, "full"))}</span>{/if}
      </label>
      <div class="stack-sm">
        <span class="form-label">{$t.wizard.race.distance}</span>
        <div class="seg seg-5" role="group" aria-label={$t.wizard.race.distance}>
          {#each distances as d}
            <button type="button" aria-pressed={form.distance === d.id} on:click={() => (form.distance = d.id)}>{d.label}</button>
          {/each}
          <button type="button" aria-pressed={form.distance === "other"} on:click={() => (form.distance = "other")}>
            {$t.wizard.race.other}
          </button>
        </div>
        {#if form.distance === "other"}
          <label>
            <span>{$t.wizard.race.customKm}</span>
            <input class="field field-sm num" type="number" inputmode="decimal" min="3" max="100" step="0.1"
                   aria-invalid={!!errors.customKm} value={form.customKm ?? ""}
                   on:input={(e) => (form.customKm = num(e.currentTarget.value))} />
            {#if errors.customKm}<span class="field-error">{errorText("customKm")}</span>{/if}
          </label>
        {/if}
      </div>
      <div class="stack-sm">
        <span class="form-label">{$t.wizard.race.goal}</span>
        <div class="seg" role="group" aria-label={$t.wizard.race.goal}>
          <button type="button" aria-pressed={form.goal === "time"} on:click={() => (form.goal = "time")}>{$t.wizard.race.time}</button>
          <button type="button" aria-pressed={form.goal === "finish"} on:click={() => (form.goal = "finish")}>{$t.wizard.race.finish}</button>
        </div>
        {#if form.goal === "time"}
          <div class="stack-sm">
            <span class="form-label">{$t.wizard.race.goalTime}</span>
            <TimeInput bind:seconds={form.goalTimeS} invalid={!!errors.goalTime} />
            {#if errors.goalTime}<span class="field-error">{errorText("goalTime")}</span>
            {:else if pace}<span class="hint">{$t.wizard.race.pace($fmt.pace(pace))}</span>{/if}
          </div>
        {:else}
          <p class="hint">{$t.wizard.race.finishHelp}</p>
        {/if}
      </div>
      <div class="wizard-nav">
        <a class="btn btn-quiet" href="/plan">{$t.common.cancel}</a>
        <button type="submit" class="btn">{$t.wizard.next}</button>
      </div>
    </form>
  {:else if step === 2}
    <form class="form" novalidate on:submit|preventDefault={next}>
      <label>
        <span>{$t.wizard.fitness.weeklyKm}</span>
        <input class="field field-sm num" type="number" inputmode="numeric" min="0" max="200" step="1"
               aria-invalid={!!errors.weeklyKm} value={form.weeklyKm ?? ""}
               on:input={(e) => (form.weeklyKm = num(e.currentTarget.value))} />
        {#if errors.weeklyKm}<span class="field-error">{errorText("weeklyKm")}</span>
        {:else}<span class="hint">{$t.wizard.fitness.weeklyKmHelp}</span>{/if}
      </label>
      <label>
        <span>{$t.wizard.fitness.hrMax}</span>
        <input class="field field-sm num" type="number" inputmode="numeric" min="120" max="230" step="1"
               aria-invalid={!!errors.hrMax} value={form.hrMax ?? ""}
               on:input={(e) => (form.hrMax = num(e.currentTarget.value))} />
        {#if errors.hrMax}<span class="field-error">{errorText("hrMax")}</span>
        {:else}<span class="hint">{$t.wizard.fitness.hrMaxHelp}</span>{/if}
      </label>
      <section class="surface-block form">
        <div>
          <p class="row-title">{$t.wizard.fitness.optional}</p>
          <p class="hint">{$t.wizard.fitness.optionalHelp}</p>
        </div>
        <label>
          <span>{$t.wizard.fitness.vma}</span>
          <input class="field field-sm num" type="number" inputmode="decimal" min="5" max="30" step="0.1"
                 aria-invalid={!!errors.vmaKmh} value={form.vmaKmh ?? ""}
                 on:input={(e) => (form.vmaKmh = num(e.currentTarget.value))} />
          {#if errors.vmaKmh}<span class="field-error">{errorText("vmaKmh")}</span>{/if}
        </label>
        <div class="stack-sm">
          <span class="form-label">{$t.wizard.fitness.pr}</span>
          <div class="seg seg-5" role="group" aria-label={$t.wizard.fitness.pr}>
            <button type="button" aria-pressed={form.prDistance === null}
                    on:click={() => (form = { ...form, prDistance: null, prTimeS: null })}>
              {$t.wizard.fitness.prNone}
            </button>
            {#each distances as d}
              <button type="button" aria-pressed={form.prDistance === d.id} on:click={() => (form.prDistance = d.id)}>{d.label}</button>
            {/each}
          </div>
          {#if form.prDistance}
            <span class="form-label">{$t.wizard.fitness.prTime}</span>
            <TimeInput bind:seconds={form.prTimeS} invalid={!!errors.prTime} />
            {#if errors.prTime}<span class="field-error">{errorText("prTime")}</span>{/if}
          {/if}
        </div>
      </section>
      <div class="wizard-nav">
        <button type="button" class="btn btn-quiet" on:click={back}>{$t.wizard.back}</button>
        <button type="submit" class="btn">{$t.wizard.next}</button>
      </div>
    </form>
  {:else if step === 3}
    <form class="form" novalidate on:submit|preventDefault={next}>
      <div class="stack-sm">
        <span class="form-label">{$t.wizard.days.runDays}</span>
        <div class="days days-lg" role="group" aria-label={$t.wizard.days.runDays}>
          {#each DAYS as day}
            <button type="button" class="chip" aria-pressed={form.runDays.includes(day)}
                    aria-label={$fmt.weekday(day, "long")} on:click={() => (form = toggleDay(form, day))}>
              {$fmt.weekday(day, "short")}
            </button>
          {/each}
        </div>
        {#if errors.runDays}<span class="field-error">{errorText("runDays")}</span>
        {:else}<span class="hint">{$t.wizard.days.count(form.runDays.length)} · {$t.wizard.days.runDaysHelp}</span>{/if}
      </div>
      <div class="stack-sm">
        <span class="form-label">{$t.wizard.days.longRun}</span>
        {#if form.runDays.length > 0}
          <div class="seg" role="group" aria-label={$t.wizard.days.longRun}
               style="grid-auto-flow: row; grid-template-columns: repeat({Math.min(form.runDays.length, 7)}, minmax(0, 1fr));">
            {#each form.runDays as day}
              <button type="button" aria-pressed={form.longRunDay === day} aria-label={$fmt.weekday(day, "long")}
                      on:click={() => (form.longRunDay = day)}>
                {$fmt.weekday(day, "short")}
              </button>
            {/each}
          </div>
        {/if}
        {#if errors.longRunDay}<span class="field-error">{errorText("longRunDay")}</span>
        {:else}<span class="hint">{$t.wizard.days.longRunHelp}</span>{/if}
      </div>
      <div class="wizard-nav">
        <button type="button" class="btn btn-quiet" on:click={back}>{$t.wizard.back}</button>
        <button type="submit" class="btn">{$t.wizard.toPreview}</button>
      </div>
    </form>
  {:else}
    {#if previewing && !draft}
      <div class="waiting"><span class="pulse"></span><p class="muted">{$t.wizard.preview.building}</p></div>
    {:else if previewError}
      <div class="empty">
        <p class="subhead">{previewError}</p>
        <div class="actions">
          <button type="button" class="btn btn-quiet" on:click={() => show(1)}>{$t.wizard.preview.fix}</button>
          <button type="button" class="btn btn-quiet" on:click={retryPreview}>{$t.common.retry}</button>
        </div>
      </div>
    {:else if draft}
      <div class="page">
        <div>
          <h2 class="headline">{form.raceName}</h2>
          <p class="muted" style="margin-top: 6px;">
            {[
              $fmt.date(draft.race_date, "full"),
              `${$fmt.num(distanceKm(form) ?? 0, 3)} km`,
              draft.goal_time_s ? $t.settings.plan.goalLine($fmt.raceTime(draft.goal_time_s)) : $t.wizard.race.finish,
            ].join(" · ")}
          </p>
        </div>
        <div class="wizard-nav">
          <button type="button" class="btn btn-quiet" on:click={() => show(1)} disabled={creating}>{$t.wizard.preview.change}</button>
          <button type="button" class="btn" on:click={() => create(false)} disabled={creating}>
            {creating && !replaceOpen ? $t.wizard.preview.creating : $t.wizard.preview.create}
          </button>
        </div>
        <PlanPreview {draft} />
        <div class="wizard-nav">
          <button type="button" class="btn btn-quiet" on:click={() => show(1)} disabled={creating}>{$t.wizard.preview.change}</button>
          <button type="button" class="btn" on:click={() => create(false)} disabled={creating}>
            {creating && !replaceOpen ? $t.wizard.preview.creating : $t.wizard.preview.create}
          </button>
        </div>
      </div>
    {/if}
  {/if}
</div>

<Dialog bind:open={replaceOpen} title={$t.wizard.replace.title}>
  <p>{$t.wizard.replace.intro}</p>
  <ul class="replace-points">
    {#each $t.wizard.replace.points as point}<li>{point}</li>{/each}
  </ul>
  <a class="btn btn-quiet" href={api.exportPlanUrl()} download>
    <Download size={16} /> {$t.wizard.replace.export}
  </a>
  <button type="button" class="btn btn-quiet btn-danger" on:click={() => create(true)} disabled={creating}>
    {creating ? $t.wizard.replace.replacing : $t.wizard.replace.confirm}
  </button>
  <button type="button" class="btn btn-quiet" on:click={() => (replaceOpen = false)} disabled={creating}>
    {$t.common.cancel}
  </button>
</Dialog>
