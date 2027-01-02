<script lang="ts">
  import "../app.css";
  import type { Snippet } from "svelte";
  import { afterNavigate } from "$app/navigation";
  import { page } from "$app/state";
  import { Activity, CalendarRange, Settings, Sunrise } from "@lucide/svelte";
  import { t } from "#lib/i18n/index.ts";
  import { loadHome } from "#lib/stores/home.ts";
  import { toast } from "#lib/stores/toast.ts";
  import BilanDetail from "#lib/components/BilanDetail.svelte";
  import Sheet from "#lib/components/Sheet.svelte";
  import WorkoutDetail from "#lib/components/WorkoutDetail.svelte";

  let { children }: { children: Snippet } = $props();

  const path = $derived(page.url.pathname as string);
  // The login screen is a one-screen page: no menu.
  const solo = $derived(path === "/admin");
  const detail = $derived(page.state.detail);
  // The home button's address, asked once the signed-in screens are reached.
  $effect(() => {
    if (!solo) loadHome();
  });

  const tabs = $derived([
    { href: "/today", label: $t.nav.today, icon: Sunrise, match: ["/today"] },
    { href: "/plan", label: $t.nav.plan, icon: CalendarRange, match: ["/plan", "/workout"] },
    { href: "/bilans", label: $t.nav.bilans, icon: Activity, match: ["/bilans"] },
    { href: "/settings", label: $t.nav.settings, icon: Settings, match: ["/settings"] },
  ]);

  // The page scrolls inside .main, not the window: reset it on navigation.
  // Not when a detail sheet opens over the page (a shallow navigation).
  let main: HTMLElement | undefined = $state();
  afterNavigate((nav) => {
    if (nav.type !== "popstate" && !nav.shallow && main) main.scrollTop = 0;
  });
</script>

{#if solo}
  {@render children()}
{:else}
  <div class="shell">
    <nav class="nav" aria-label={$t.nav.label}>
      <a class="wordmark" href="/today">Marathon</a>
      <ul>
        {#each tabs as tab}
          <li>
            <a href={tab.href} aria-current={tab.match.some((m) => path.startsWith(m)) ? "page" : undefined}>
              <tab.icon size={20} />
              <span>{tab.label}</span>
            </a>
          </li>
        {/each}
      </ul>
    </nav>
    <main class="main" bind:this={main}>
      {@render children()}
    </main>
  </div>
{/if}

<!-- A session or a review opened over the current page (see #lib/detail.ts). -->
{#if detail}
  <Sheet open bare title={detail.kind === "workout" ? $t.nav.plan : $t.nav.bilans} on:close={() => history.back()}>
    {#if detail.kind === "workout"}
      <WorkoutDetail workout={detail.data.workout} />
    {:else}
      <BilanDetail data={detail.data} />
    {/if}
  </Sheet>
{/if}

{#if $toast}
  <div class="toast" role="status">{$toast}</div>
{/if}
