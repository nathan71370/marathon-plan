<script lang="ts">
  import { onMount } from "svelte";
  import { Check, ChevronRight, Copy } from "@lucide/svelte";
  import { api } from "#lib/api.ts";
  import { errText, fmt, t } from "#lib/i18n/index.ts";
  import { NO_PLAN, planStore } from "#lib/stores/plan.ts";
  import { todayStore } from "#lib/stores/today.ts";
  import { toast } from "#lib/stores/toast.ts";
  import AiPanel from "#lib/components/AiPanel.svelte";
  import GarminLoginModal from "#lib/components/GarminLoginModal.svelte";
  import NotificationsPanel from "#lib/components/NotificationsPanel.svelte";
  import PhysiologyPanel from "#lib/components/PhysiologyPanel.svelte";
  import SyncPlanModal from "#lib/components/SyncPlanModal.svelte";
  import TopBar from "#lib/components/TopBar.svelte";
  import type { CalendarInfo, HealthResponse, SyncStatus } from "#lib/types.ts";

  let health: HealthResponse | null = null;
  let resettingPlan = false;
  let calendar: CalendarInfo | null = null;
  let copied = false;
  let loginOpen = false;
  let loadingLogout = false;
  let syncStatus: SyncStatus | null = null;
  let syncModal: SyncPlanModal;
  /** True once the first round of requests has answered, even with failures. */
  let loaded = false;

  async function refreshAll() {
    try { health = await api.health(); } catch { /* shown as unknown */ }
    try { calendar = await api.getCalendarInfo(); } catch { /* section stays on "loading" */ }
    try { syncStatus = await api.getSyncStatus(); } catch { /* shown as nothing to sync */ }
    loaded = true;
  }

  onMount(async () => {
    planStore.load();
    await refreshAll();
    // Links such as /settings#ai (from the recalculation sheet) land on their section.
    const target = location.hash ? document.getElementById(location.hash.slice(1)) : null;
    target?.scrollIntoView({ block: "start" });
  });

  async function resetPlan() {
    if (!confirm($t.settings.plan.resetConfirm)) return;
    resettingPlan = true;
    try {
      await api.resetPlan();
      await Promise.all([planStore.load({ force: true }), todayStore.load()]);
      toast.show($t.settings.plan.resetDone);
    } catch (e) {
      toast.show($errText(e));
    } finally {
      resettingPlan = false;
    }
  }

  async function copyUrl() {
    if (!calendar) return;
    await navigator.clipboard.writeText(calendar.https_url);
    copied = true;
    setTimeout(() => (copied = false), 2000);
  }

  async function logoutGarmin() {
    if (!confirm($t.settings.garmin.disconnectConfirm)) return;
    loadingLogout = true;
    try {
      await api.deleteGarminCredentials();
      await refreshAll();
    } finally {
      loadingLogout = false;
    }
  }

  async function unsyncPlan() {
    if (!confirm($t.settings.sync.removeConfirm)) return;
    try {
      await api.unsyncPlan();
    } catch (e) {
      toast.show($errText(e));
    }
    await refreshAll();
  }

  $: garminOk = health?.garmin === "ok";
  $: plan = $planStore.data?.plan ?? null;
  $: noPlan = $planStore.code === NO_PLAN;
</script>

<TopBar title={$t.settings.title} />

<div class="settings">
  <section>
    <h2 class="section-title">{$t.settings.garmin.title}</h2>
    <div class="surface-block split">
      {#if garminOk}
        <div>
          <p class="row-title">{health?.garmin_display_name ?? "Garmin"}</p>
          <p class="hint">{$t.settings.garmin.connected}</p>
        </div>
        <button type="button" class="btn btn-quiet btn-danger" on:click={logoutGarmin} disabled={loadingLogout}>
          {$t.settings.garmin.disconnect}
        </button>
      {:else}
        <div>
          {#if health?.garmin === "error"}
            <p class="hint danger">{$t.settings.garmin.lastError}</p>
          {/if}
        </div>
        <button type="button" class="btn" on:click={() => (loginOpen = true)}>{$t.settings.garmin.connect}</button>
      {/if}
    </div>
  </section>

  <section>
    <h2 class="section-title">{$t.settings.sync.title}</h2>
    <div class="surface-block stack">
      <div>
        <p class="row-title">
          {#if !syncStatus}{loaded ? $t.settings.sync.none : $t.common.loading}
          {:else if syncStatus.in_sync === 0 && syncStatus.out_of_sync === 0}{$t.settings.sync.none}
          {:else if syncStatus.in_sync === 0}{$t.settings.sync.never}
          {:else if syncStatus.out_of_sync > 0}{$t.settings.sync.partial(syncStatus.in_sync, syncStatus.out_of_sync)}
          {:else}{$t.settings.sync.ok(syncStatus.in_sync)}{/if}
        </p>
        {#if syncStatus?.last_sync_at}
          <p class="hint">{$t.settings.sync.last($fmt.dateTime(syncStatus.last_sync_at))}</p>
        {/if}
      </div>
      <div class="actions">
        <button type="button" class="btn" on:click={() => syncModal.start()} disabled={!garminOk}>
          {$t.settings.sync.start}
        </button>
        <button type="button" class="btn btn-quiet btn-danger" on:click={unsyncPlan}
                disabled={!garminOk || (syncStatus?.in_sync ?? 0) === 0}>
          {$t.settings.sync.remove}
        </button>
      </div>
    </div>
  </section>

  <section>
    <h2 class="section-title">{$t.settings.notifications}</h2>
    <NotificationsPanel />
  </section>

  <section>
    <h2 class="section-title">{$t.settings.physiology}</h2>
    <PhysiologyPanel />
  </section>

  <section id="ai">
    <h2 class="section-title">{$t.settings.ai}</h2>
    <AiPanel />
  </section>

  {#if calendar || !loaded}
  <section>
    <h2 class="section-title">{$t.settings.calendar.title}</h2>
    <div class="surface-block stack">
      {#if calendar}
        <div class="actions">
          <a class="btn" href={calendar.webcal_url}>{$t.settings.calendar.subscribe}</a>
          <button type="button" class="btn btn-quiet" on:click={copyUrl}>
            {#if copied}<Check size={16} /> {$t.settings.calendar.copied}
            {:else}<Copy size={16} /> {$t.settings.calendar.copy}{/if}
          </button>
        </div>
        <p class="hint">{$t.settings.calendar.help(calendar.morning_recap_time)}</p>
      {:else}
        <p class="muted">{$t.common.loading}</p>
      {/if}
    </div>
  </section>
  {/if}

  <section>
    <h2 class="section-title">{$t.settings.plan.title}</h2>
    <div class="rows">
      <div class="surface-block">
        {#if plan}
          <p class="row-title">{plan.race_name}</p>
          <p class="hint">
            {[
              $fmt.date(plan.race_date, "full"),
              plan.goal_time ? $t.settings.plan.goalLine(plan.goal_time) : "",
            ].filter(Boolean).join(" · ")}
          </p>
        {:else if noPlan}
          <p class="muted">{$t.settings.plan.none}</p>
        {:else}
          <p class="muted">{$t.common.loading}</p>
        {/if}
      </div>
      <a class="row" href="/plan/new">
        <span class="row-main" style="white-space: normal;">
          <span class="row-title">{noPlan ? $t.noPlan.create : $t.settings.plan.newPlan}</span>
          <span class="row-sub" style="white-space: normal;">{noPlan ? $t.noPlan.help : $t.settings.plan.newPlanHelp}</span>
        </span>
        <span class="row-end"><ChevronRight size={16} /></span>
      </a>
      {#if !noPlan}
      <a class="row" href={api.exportPlanUrl()}>
        <span class="row-main" style="white-space: normal;">
          <span class="row-title">{$t.settings.plan.export}</span>
          <span class="row-sub" style="white-space: normal;">{$t.settings.plan.exportHelp}</span>
        </span>
      </a>
      <button type="button" class="row" on:click={resetPlan} disabled={resettingPlan}>
        <span class="row-main">
          <span class="row-title danger">{$t.settings.plan.reset}</span>
          <span class="row-sub" style="white-space: normal;">{$t.settings.plan.resetHelp}</span>
        </span>
      </button>
      {/if}
    </div>
  </section>

  <section>
    <h2 class="section-title">{$t.settings.about.title}</h2>
    <ul class="surface-block zone-list">
      <li><span>{$t.settings.about.version}</span><b>{health?.version ?? "?"}</b></li>
      <li><span>{$t.settings.about.db}</span><span>{health?.db ?? "?"}</span></li>
      <li><span>{$t.settings.about.garmin}</span><span>{health?.garmin ?? "?"}</span></li>
    </ul>
  </section>
</div>

<GarminLoginModal bind:open={loginOpen} on:loggedIn={refreshAll} />
<SyncPlanModal bind:this={syncModal} on:finished={refreshAll} />
