<!-- Time spent in each heart rate zone: one bar, five strengths of ink. -->
<script lang="ts">
  import { fmt, t } from "#lib/i18n/index.ts";

  export let hrZones: Record<string, number> = {};
  export let hrZonesPlan: Record<string, number> = {};
  export let zoneBounds: Record<string, [number, number]> = {};
  export let totalDurationS: number | null = null;

  const ORDER = ["z1", "z2", "z3", "z4", "z5"] as const;

  $: source = Object.keys(hrZonesPlan).length ? hrZonesPlan : hrZones;
  $: isFallback = !Object.keys(hrZonesPlan).length && Object.keys(hrZones).length > 0;
  $: total = ORDER.reduce((s, k) => s + (source[k] ?? 0), 0);

  const mins = (v: number | undefined) => `${Math.round((v ?? 0) / 60)} min`;
  const range = (z: string) => (zoneBounds[z] ? `${zoneBounds[z][0]}–${zoneBounds[z][1]} bpm` : "");
</script>

{#if total > 0}
  <section>
    <div class="split" style="margin-bottom: 10px;">
      <h3 style="margin: 0;">{$t.bilans.zones}</h3>
      {#if totalDurationS}
        <span class="hint">{$t.bilans.total($fmt.duration(totalDurationS))}</span>
      {/if}
    </div>
    <div class="zones" role="img" aria-label={$t.bilans.zones}>
      {#each ORDER as z}
        {#if (source[z] ?? 0) > 0}
          <i data-zone={z} style="width: {((source[z] ?? 0) / total) * 100}%"
             title="{z.toUpperCase()} · {mins(source[z])}"></i>
        {/if}
      {/each}
    </div>
    <ul class="zone-list" style="margin-top: 10px;">
      {#each ORDER as z}
        {#if (source[z] ?? 0) > 0 || zoneBounds[z]}
          <li>
            <span><span class="zone-key" data-zone={z}></span>{z.toUpperCase()}{range(z) ? ` · ${range(z)}` : ""}</span>
            <span>{mins(source[z])}</span>
          </li>
        {/if}
      {/each}
    </ul>
    {#if isFallback}
      <p class="hint" style="margin-top: 8px;">{$t.bilans.zonesFallback}</p>
    {/if}
  </section>
{/if}
