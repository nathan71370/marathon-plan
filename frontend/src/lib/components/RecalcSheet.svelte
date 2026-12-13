<!-- Recalculate the plan from the sessions done: optional note, launch, wait,
     then review the coach's proposal change by change. -->
<script lang="ts">
  import { createEventDispatcher } from "svelte";
  import { errorCode } from "#lib/api.ts";
  import { codeText, errText, fmt, kindLabel, lang, t } from "#lib/i18n/index.ts";
  import { proposalStore } from "#lib/stores/proposal.ts";
  import { toast } from "#lib/stores/toast.ts";
  import Sheet from "./Sheet.svelte";
  import SyncPlanModal from "./SyncPlanModal.svelte";
  import type { Proposal, ProposalChange, ProposalSide } from "#lib/types.ts";

  export let open = false;

  /** Fired when the plan or its Garmin sync state may have changed. */
  const dispatch = createEventDispatcher<{ changed: void }>();

  const NOTE_MAX = 1000;
  /** Errors that are fixed in Settings → AI. */
  const KEY_ERRORS = ["no_key", "unreadable_key", "bad_key", "bad_model"];

  let note = "";
  let busy: "" | "start" | "apply" | "discard" | "revert" = "";
  let error = "";
  let errorIsKey = false;
  /** Shows the "plan updated" screen right after applying. */
  let justApplied = false;
  let appliedCount = 0;
  /** After a failure, "try again" goes back to the form. */
  let retrying = false;
  let syncModal: SyncPlanModal;

  $: proposal = $proposalStore.proposal;
  $: status = proposal?.status ?? null;

  type View = "form" | "running" | "review" | "failed" | "applied";
  $: view = ((): View => {
    if (status === "running") return "running";
    if (status === "ready") return "review";
    if (status === "failed" && !retrying) return "failed";
    if (status === "applied" && justApplied) return "applied";
    return "form";
  })();

  // Ticked changes, reset whenever another proposal arrives.
  let kept = new Set<number>();
  let keptFor: number | null = null;
  $: if (proposal && proposal.status === "ready" && keptFor !== proposal.id) {
    keptFor = proposal.id;
    kept = new Set(proposal.changes.map((c) => c.workout_id));
  }

  $: groups = groupByWeek(proposal?.changes ?? []);

  function groupByWeek(changes: ProposalChange[]): Array<{ week: number; changes: ProposalChange[] }> {
    const byWeek = new Map<number, ProposalChange[]>();
    for (const c of [...changes].sort((a, b) => a.date.localeCompare(b.date))) {
      byWeek.set(c.week_number, [...(byWeek.get(c.week_number) ?? []), c]);
    }
    return [...byWeek.entries()].map(([week, list]) => ({ week, changes: list }));
  }

  function toggle(id: number) {
    if (kept.has(id)) kept.delete(id);
    else kept.add(id);
    kept = kept;
  }

  function sideTitle(side: ProposalSide): string {
    if (side.kind === "rest") return $t.common.rest;
    return side.distance_km != null ? `${$kindLabel(side.kind)} · ${$fmt.km(side.distance_km)}` : $kindLabel(side.kind);
  }

  function fail(e: unknown) {
    error = $errText(e);
    errorIsKey = KEY_ERRORS.includes(errorCode(e) ?? "");
  }

  async function run(what: typeof busy, action: () => Promise<void>) {
    busy = what;
    error = "";
    errorIsKey = false;
    try {
      await action();
    } catch (e) {
      fail(e);
      // The server knows better than we do what state the proposal is in.
      await proposalStore.load();
    } finally {
      busy = "";
    }
  }

  const start = () =>
    run("start", async () => {
      justApplied = false;
      await proposalStore.start(note.trim() || null, $lang);
      retrying = false;
      note = "";
    });

  const apply = (p: Proposal) =>
    run("apply", async () => {
      const ids = p.changes.map((c) => c.workout_id).filter((id) => kept.has(id));
      // Everything ticked: let the server apply the whole proposal.
      await proposalStore.apply(p.id, ids.length === p.changes.length ? undefined : ids);
      appliedCount = ids.length;
      justApplied = true;
      dispatch("changed");
    });

  const discard = (p: Proposal, quiet = false) =>
    run("discard", async () => {
      await proposalStore.discard(p.id);
      retrying = false;
      if (!quiet) toast.show($t.recalc.discarded);
      open = false;
    });

  const revert = (p: Proposal) =>
    run("revert", async () => {
      if (!confirm($t.recalc.revertConfirm)) return;
      await proposalStore.revert(p.id);
      justApplied = false;
      toast.show($t.recalc.reverted);
      dispatch("changed");
    });

  function retry(p: Proposal) {
    note = p.note ?? "";
    retrying = true;
  }

  function closed() {
    error = "";
    justApplied = false;
  }
</script>

<Sheet bind:open title={$t.recalc.title} on:close={closed}>
  {#if view === "form"}
    <form class="form" on:submit|preventDefault={start}>
      <p>{$t.recalc.intro}</p>
      <label>
        <span>{$t.recalc.note}</span>
        <textarea class="textarea" bind:value={note} maxlength={NOTE_MAX} rows="3"
                  placeholder={$t.recalc.notePlaceholder}></textarea>
        {#if note.length > NOTE_MAX - 200}
          <span class="counter">{note.length} / {NOTE_MAX}</span>
        {/if}
      </label>
      {#if error}
        <p class="form-error" role="alert">{error}</p>
        {#if errorIsKey}<a class="link" href="/settings#ai">{$t.recalc.goToAi}</a>{/if}
      {/if}
      <button type="submit" class="btn" disabled={busy !== ""}>
        {busy === "start" ? $t.recalc.starting : $t.recalc.start}
      </button>
      <p class="hint">{$t.recalc.slow}</p>
    </form>

    {#if proposal && proposal.status === "applied"}
      <div class="surface-block stack-sm">
        <p>{$t.recalc.lastApplied($fmt.dateTime(proposal.applied_at ?? proposal.created_at))}</p>
        <button type="button" class="btn btn-quiet btn-sm" style="justify-self: start;"
                disabled={busy !== ""} on:click={() => revert(proposal)}>
          {busy === "revert" ? $t.recalc.reverting : $t.recalc.revert}
        </button>
      </div>
    {/if}

  {:else if view === "running" && proposal}
    <div class="waiting" role="status">
      <div class="pulse"></div>
      <p class="subhead">{$t.recalc.runningTitle}</p>
      <p class="muted">{$t.recalc.runningHelp}</p>
    </div>
    {#if proposal.note}
      <div class="note"><b>{$t.recalc.yourNote}</b><br />{proposal.note}</div>
    {/if}

  {:else if view === "review" && proposal}
    {#if proposal.summary}
      <section>
        <h3>{$t.recalc.summary}</h3>
        <p class="notes">{proposal.summary}</p>
      </section>
    {/if}

    {#if proposal.changes.length === 0}
      <div class="surface-block stack-sm">
        <p class="subhead">{$t.recalc.nothing}</p>
        <p class="muted">{$t.recalc.nothingHelp}</p>
      </div>
      {#if error}<p class="form-error" role="alert">{error}</p>{/if}
      <button type="button" class="btn" disabled={busy !== ""} on:click={() => discard(proposal, true)}>
        {$t.common.close}
      </button>
    {:else}
      <section class="stack">
        <h3 style="margin: 0;">{$t.recalc.changes(proposal.changes.length)}</h3>
        {#each groups as g (g.week)}
          <div class="stack-sm">
            <p class="eyebrow">{$t.common.week(g.week)}</p>
            {#each g.changes as c (c.workout_id)}
              <div class="change" data-off={!kept.has(c.workout_id)}>
                <label class="change-head">
                  <input type="checkbox" checked={kept.has(c.workout_id)} on:change={() => toggle(c.workout_id)}
                         aria-label={$t.recalc.keep} />
                  {$fmt.date(c.date, "long")}
                </label>
                <div class="change-body">
                  <div class="change-side" data-side="before">
                    <span>{$t.recalc.before}</span>
                    <div>
                      <p>{sideTitle(c.before)}</p>
                      {#if c.before.description && c.before.kind !== "rest"}<p class="small notes">{c.before.description}</p>{/if}
                    </div>
                  </div>
                  <div class="change-side" data-side="after">
                    <span>{$t.recalc.after}</span>
                    <div>
                      <p class="row-title">{sideTitle(c.after)}</p>
                      {#if c.after.description && c.after.kind !== "rest"}<p class="small notes">{c.after.description}</p>{/if}
                    </div>
                  </div>
                  {#if c.reason}<p class="change-reason">{c.reason}</p>{/if}
                </div>
              </div>
            {/each}
          </div>
        {/each}
      </section>

      {#if error}<p class="form-error" role="alert">{error}</p>{/if}
      <div class="actions">
        <button type="button" class="btn" disabled={busy !== "" || kept.size === 0} on:click={() => apply(proposal)}>
          {busy === "apply" ? $t.recalc.applying : $t.recalc.apply(kept.size)}
        </button>
        <button type="button" class="btn btn-quiet" disabled={busy !== ""} on:click={() => discard(proposal)}>
          {$t.recalc.discard}
        </button>
      </div>
    {/if}
    {#if proposal.model}<p class="hint">{$t.recalc.model(proposal.model)}</p>{/if}

  {:else if view === "failed" && proposal}
    <div class="stack">
      <p class="subhead">{$t.recalc.failedTitle}</p>
      <p class="form-error" role="alert">{$codeText(proposal.error_code)}</p>
      {#if KEY_ERRORS.includes(proposal.error_code ?? "")}
        <a class="link" href="/settings#ai">{$t.recalc.goToAi}</a>
      {/if}
      {#if error}<p class="form-error" role="alert">{error}</p>{/if}
      <div class="actions">
        <button type="button" class="btn" disabled={busy !== ""} on:click={() => retry(proposal)}>{$t.common.retry}</button>
        <button type="button" class="btn btn-quiet" disabled={busy !== ""} on:click={() => discard(proposal)}>
          {$t.recalc.discard}
        </button>
      </div>
    </div>

  {:else if view === "applied" && proposal}
    <div class="stack">
      <div>
        <p class="subhead">{$t.recalc.appliedTitle}</p>
        <p class="muted">{$t.recalc.appliedHelp(appliedCount)}</p>
      </div>
      <div class="surface-block stack-sm">
        <p>{$t.recalc.garminNote}</p>
        <button type="button" class="btn btn-sm" style="justify-self: start;" on:click={() => syncModal.start()}>
          {$t.recalc.syncNow}
        </button>
      </div>
      {#if error}<p class="form-error" role="alert">{error}</p>{/if}
      <div class="actions">
        <button type="button" class="btn btn-quiet" on:click={() => { open = false; closed(); }}>{$t.common.close}</button>
        <button type="button" class="btn btn-quiet" disabled={busy !== ""} on:click={() => revert(proposal)}>
          {busy === "revert" ? $t.recalc.reverting : $t.recalc.revert}
        </button>
      </div>
    </div>
  {/if}
</Sheet>

<SyncPlanModal bind:this={syncModal} on:finished={() => dispatch("changed")} />
