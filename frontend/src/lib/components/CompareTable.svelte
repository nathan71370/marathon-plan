<!-- Planned against actual for one run. -->
<script lang="ts">
  import { fmt, t } from "#lib/i18n/index.ts";
  import type { Activity, Workout } from "#lib/types.ts";

  export let activity: Activity;
  export let workout: Workout | null = null;

  type Tone = "good" | "neutral" | "warn";
  type Row = { label: string; planned: string; actual: string; tone: Tone };

  $: rows = ((): Row[] => {
    const L = $t.bilans.rows;
    const plannedKm = workout?.distance_km ?? null;
    const actualKm = activity.distance_m / 1000;
    let distTone: Tone = "neutral";
    if (plannedKm != null && plannedKm > 0) {
      const gap = Math.abs(actualKm - plannedKm) / plannedKm;
      distTone = gap < 0.05 ? "good" : gap < 0.2 ? "neutral" : "warn";
    }
    const drift = activity.hr_drift_pct;
    const cadence = activity.avg_cadence_spm;
    return [
      { label: L.distance, planned: plannedKm != null ? $fmt.km(plannedKm) : "—",
        actual: $fmt.kmFromMeters(activity.distance_m), tone: distTone },
      { label: L.pace, planned: "—", actual: $fmt.pace(activity.avg_pace_s_per_km), tone: "neutral" },
      { label: L.hr, planned: "—", actual: activity.avg_hr == null ? "—" : `${activity.avg_hr} bpm`, tone: "neutral" },
      { label: L.drift, planned: `< ${$fmt.pct(5)}`,
        actual: drift == null ? "—" : $fmt.pct(drift * 100, 1),
        tone: drift == null ? "neutral" : drift < 0.05 ? "good" : drift < 0.08 ? "neutral" : "warn" },
      { label: L.cadence, planned: "≥ 165",
        actual: cadence == null ? "—" : `${cadence} spm`,
        tone: cadence == null ? "neutral" : cadence >= 165 ? "good" : "warn" },
      { label: L.gct, planned: "—", actual: activity.avg_gct_ms == null ? "—" : `${activity.avg_gct_ms} ms`, tone: "neutral" },
      { label: L.elevation, planned: "—",
        actual: activity.elevation_gain_m == null ? "—" : `${activity.elevation_gain_m} m`, tone: "neutral" },
    ];
  })();

  // Neutral palette: a filled tag when on target, the alert colour when off.
  const TONES: Record<Tone, string> = { good: "ink", neutral: "", warn: "danger" };
</script>

<section>
  <h3>{$t.bilans.compare}</h3>
  <div class="table-wrap table-plain">
    <table class="table">
      <thead>
        <tr>
          <th scope="col"><span class="sr">{$t.bilans.compare}</span></th>
          <th scope="col">{$t.bilans.planned}</th>
          <th scope="col">{$t.bilans.actual}</th>
        </tr>
      </thead>
      <tbody>
        {#each rows as r}
          <tr>
            <th scope="row">{r.label}</th>
            <td class="muted">{r.planned}</td>
            <td><span class="tag" data-tone={TONES[r.tone]}>{r.actual}</span></td>
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
</section>
