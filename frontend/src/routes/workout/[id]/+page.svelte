<!-- Full-page version of a session (direct link, reload, notification). Inside
     the app, sessions open as a side sheet instead. -->
<script lang="ts">
  import { kindLabel, t } from "#lib/i18n/index.ts";
  import TopBar from "#lib/components/TopBar.svelte";
  import WorkoutDetail from "#lib/components/WorkoutDetail.svelte";
  import type { Workout } from "#lib/types.ts";

  export let data: { workout: Workout };
</script>

<TopBar title={$kindLabel(data.workout.kind)} back="/plan" backLabel={$t.nav.plan} />
<div class="page detail-page">
  <WorkoutDetail workout={data.workout} />
</div>
