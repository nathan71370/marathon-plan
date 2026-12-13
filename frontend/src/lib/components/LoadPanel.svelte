<script lang="ts">
  import { fmt, t } from "#lib/i18n/index.ts";
  import type { PhaseLoad } from "#lib/types.ts";

  export let phases: PhaseLoad[];
  export let loaded: boolean;

  const pct = (v: number | null, f: (n: number) => string) => (v !== null ? f(v) : "—");
</script>

{#if !loaded}
  <p class="muted">{$t.common.loading}</p>
{:else if phases.length === 0}
  <div class="empty"><p class="subhead">{$t.bilans.load.empty}</p></div>
{:else}
  <div class="table-wrap">
    <table class="table" style="min-width: 520px;">
      <thead>
        <tr>
          <th scope="col">{$t.bilans.load.phase}</th>
          <th scope="col">{$t.bilans.load.weeks}</th>
          <th scope="col">{$t.bilans.load.kmPlanned}</th>
          <th scope="col">{$t.bilans.load.kmActual}</th>
          <th scope="col">Z2</th>
          <th scope="col">Z3+</th>
        </tr>
      </thead>
      <tbody>
        {#each phases as p}
          <tr>
            <th scope="row" style="font-weight: 600;">{p.phase}</th>
            <td class="muted">{p.weeks_count}</td>
            <td>{$fmt.num(p.km_planned_total, 0)}</td>
            <td>{$fmt.num(p.km_actual_total, 0)}</td>
            <td>{pct(p.z2_pct, $fmt.pct)}</td>
            <td>{pct(p.z3plus_pct, $fmt.pct)}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
  <p class="hint">{$t.bilans.load.note}</p>
{/if}
