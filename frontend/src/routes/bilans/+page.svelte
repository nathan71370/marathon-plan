<script lang="ts">
  import { onMount } from "svelte";
  import { ChevronRight, RefreshCw } from "@lucide/svelte";
  import { activityDay, bilans, matchedBilans, unmatchedBilans } from "#lib/stores/bilans.ts";
  import { planStore } from "#lib/stores/plan.ts";
  import { stats } from "#lib/stores/stats.ts";
  import { errText, fmt, t, verdictText } from "#lib/i18n/index.ts";
  import { openDetail } from "#lib/detail.ts";
  import LoadPanel from "#lib/components/LoadPanel.svelte";
  import MatchSheet from "#lib/components/MatchSheet.svelte";
  import TopBar from "#lib/components/TopBar.svelte";
  import TrendsPanel from "#lib/components/TrendsPanel.svelte";
  import type { Activity } from "#lib/types.ts";

  export let data: { lastPullAt: string | null };

  type Tab = "activities" | "trends" | "load";
  let tab: Tab = "activities";
  $: tabs = [
    { id: "activities", label: $t.bilans.tabs.activities },
    { id: "trends", label: $t.bilans.tabs.trends },
    { id: "load", label: $t.bilans.tabs.load },
  ] as Array<{ id: Tab; label: string }>;

  onMount(() => {
    if (!$stats.loaded) stats.loadAll().catch(() => {});
  });

  let pulling = false;
  let reconciling = false;
  /** Result of the last refresh or re-match; replaces the "last sync" line. */
  let message = "";

  let sheetOpen = false;
  let sheetActivity: Activity | null = null;
  // Forget the run once the sheet is closed.
  $: if (!sheetOpen) sheetActivity = null;

  async function refresh() {
    pulling = true;
    message = "";
    try {
      const summary = await bilans.manualPull();
      message = summary.fetched === 0 ? $t.bilans.upToDate : $t.bilans.pulled(summary.fetched, summary.matched);
      stats.loadAll().catch(() => {});
    } catch {
      message = $t.bilans.pullError;
    } finally {
      pulling = false;
    }
  }

  async function reconcile() {
    reconciling = true;
    message = "";
    try {
      const summary = await bilans.reconcile();
      message = $t.bilans.reconciled(summary.examined, summary.matched);
    } catch (e) {
      message = $errText(e);
    } finally {
      reconciling = false;
    }
  }

  function timeAgo(iso: string | null): string {
    if (!iso) return $t.bilans.never;
    const seconds = Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 1000));
    if (seconds < 60) return $t.bilans.justNow;
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return $t.bilans.minAgo(minutes);
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return $t.bilans.hoursAgo(hours);
    const days = Math.floor(hours / 24);
    if (days < 7) return $t.bilans.daysAgo(days);
    return $fmt.dateTime(iso);
  }

  function onMatchClicked(a: Activity) {
    sheetActivity = a;
    sheetOpen = true;
  }

  async function handlePick(workoutId: number) {
    if (!sheetActivity) return;
    await bilans.match(sheetActivity.id, workoutId);
  }
</script>

<TopBar title={$t.bilans.title}>
  <span class="pill num">{$t.bilans.count($bilans.length)}</span>
</TopBar>

<div class="page">
  <div class="seg" role="group" aria-label={$t.bilans.tabsLabel}>
    {#each tabs as x}
      <button type="button" aria-pressed={tab === x.id} on:click={() => (tab = x.id)}>{x.label}</button>
    {/each}
  </div>

  {#if tab === "activities"}
    <div class="split">
      <p class="hint" role="status" aria-live="polite">
        {message || $t.bilans.lastSync(timeAgo(data.lastPullAt))}
      </p>
      <button type="button" class="btn btn-quiet btn-sm" on:click={refresh} disabled={pulling}
              title={$t.bilans.refreshLabel}>
        <RefreshCw size={15} class={pulling ? "spin" : ""} />
        {pulling ? $t.bilans.refreshing : $t.bilans.refresh}
      </button>
    </div>

    {#if $unmatchedBilans.length > 0}
      <section>
        <h2 class="section-title">{$t.bilans.unmatched}</h2>
        <p class="hint" style="margin: -6px 0 12px;">{$t.bilans.unmatchedHelp}</p>
        <div class="rows">
          {#each $unmatchedBilans as a (a.id)}
            <div class="row row-dashed">
              <a class="row-main" href="/bilans/{encodeURIComponent(a.id)}" on:click={(e) => openDetail(e, "bilan")}>
                <span class="row-title" style="color: var(--ink);">{$fmt.date(activityDay(a), "short")}</span>
                <span class="row-sub num">
                  {$fmt.kmFromMeters(a.distance_m)} · {$fmt.duration(a.duration_s)} · {$fmt.pace(a.avg_pace_s_per_km)}
                </span>
              </a>
              <button type="button" class="btn btn-sm" on:click={() => onMatchClicked(a)}>{$t.bilans.match}</button>
            </div>
          {/each}
        </div>
        <button type="button" class="link" style="margin-top: 12px;" on:click={reconcile} disabled={reconciling}>
          {reconciling ? $t.bilans.reconciling : $t.bilans.reconcile}
        </button>
      </section>
    {/if}

    {#if $matchedBilans.length > 0}
      <section>
        <h2 class="section-title">{$t.bilans.journal}</h2>
        <div class="rows">
          {#each $matchedBilans as a (a.id)}
            <a class="row" href="/bilans/{encodeURIComponent(a.id)}" on:click={(e) => openDetail(e, "bilan")}>
              <span class="row-main">
                <span class="row-title">{$fmt.date(activityDay(a), "short")}</span>
                <span class="row-sub num">{$fmt.kmFromMeters(a.distance_m)} · {$fmt.pace(a.avg_pace_s_per_km)}</span>
              </span>
              <span class="row-end">
                {#if a.verdict}
                  <span class="tag" data-tone={a.verdict.severity === 2 ? "danger" : a.verdict.severity === 0 ? "outline" : ""}>
                    {$verdictText.label(a.verdict.verdict)}
                  </span>
                {/if}
                <ChevronRight size={16} />
              </span>
            </a>
          {/each}
        </div>
      </section>
    {/if}

    {#if $bilans.length === 0}
      <div class="empty">
        <p class="subhead">{$t.bilans.empty}</p>
        <p class="muted">{$t.bilans.emptyHelp}</p>
      </div>
    {/if}
  {:else if tab === "trends"}
    <TrendsPanel trends={$stats.trends} loaded={$stats.loaded} />
  {:else}
    <LoadPanel phases={$stats.byPhase} loaded={$stats.loaded} />
  {/if}
</div>

<MatchSheet bind:open={sheetOpen} activity={sheetActivity} weeks={$planStore.data?.weeks ?? []} onPick={handlePick} />
