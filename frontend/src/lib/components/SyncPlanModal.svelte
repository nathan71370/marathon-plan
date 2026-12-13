<!-- Sends the plan to Garmin and shows the progress (server-sent events). -->
<script lang="ts">
  import { createEventDispatcher, onDestroy } from "svelte";
  import { api } from "#lib/api.ts";
  import { errText, t } from "#lib/i18n/index.ts";
  import Dialog from "./Dialog.svelte";
  import type { SyncEvent, SyncSummary } from "#lib/types.ts";

  export let open = false;

  const dispatch = createEventDispatcher<{ finished: void; closed: void }>();

  let es: EventSource | null = null;
  let done = 0;
  let total = 0;
  let currentLabel = "";
  let summary: SyncSummary | null = null;
  let error: string | null = null;

  function cleanup() {
    es?.close();
    es = null;
  }

  function reset() {
    done = 0; total = 0; currentLabel = "";
    summary = null; error = null;
  }

  function close() {
    cleanup();
    open = false;
    reset();
    dispatch("closed");
  }

  onDestroy(cleanup);

  export async function start() {
    reset();
    open = true;

    let jobId: string;
    try {
      const r = await api.startSyncPlan();
      jobId = r.job_id;
    } catch (e) {
      error = $errText(e);
      return;
    }

    es = api.syncPlanStream(jobId);
    es.onmessage = (ev) => {
      try {
        const data = JSON.parse(ev.data) as SyncEvent;
        if (data.type === "progress") {
          done = data.done;
          total = data.total;
          currentLabel = data.current_label;
        } else if (data.type === "done") {
          summary = data.summary;
          cleanup();
          dispatch("finished");
        } else if (data.type === "error") {
          error =
            data.code === "not_authenticated" ? $t.syncModal.notAuthenticated :
            data.code === "sync_in_progress" ? $t.syncModal.inProgress :
            (data.message ?? $t.errors.generic);
          cleanup();
        }
      } catch {
        // malformed event; ignore
      }
    };
    es.onerror = () => {
      if (!summary && !error) error = $t.syncModal.interrupted;
      cleanup();
    };
  }
</script>

<Dialog {open} title={$t.syncModal.title} on:close={close}>
  {#if error}
    <p class="form-error" role="alert">{error}</p>
  {:else if summary}
    <p class="ok">{$t.syncModal.done}</p>
    <ul class="zone-list">
      <li><span>{$t.syncModal.created}</span><b>{summary.created}</b></li>
      <li><span>{$t.syncModal.updated}</span><b>{summary.updated}</b></li>
      <li><span>{$t.syncModal.deleted}</span><b>{summary.deleted}</b></li>
      <li><span>{$t.syncModal.skipped}</span><b>{summary.skipped}</b></li>
    </ul>
  {:else}
    <p class="muted num">{total ? `${done} / ${total}` : $t.syncModal.preparing}</p>
    <span class="meter"><i style="width: {total ? (done / total) * 100 : 0}%; transition: width 0.2s;"></i></span>
    <p class="hint" style="min-height: 1.4em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">{currentLabel}</p>
  {/if}
  <button type="button" class="btn btn-quiet" on:click={close}>
    {summary || error ? $t.common.close : $t.common.cancel}
  </button>
</Dialog>
