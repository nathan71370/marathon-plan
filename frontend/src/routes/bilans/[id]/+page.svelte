<!-- Full-page version of a review (direct link or reload). Inside the app,
     reviews open as a side sheet instead. -->
<script lang="ts">
  import { t } from "#lib/i18n/index.ts";
  import TopBar from "#lib/components/TopBar.svelte";
  import BilanDetail from "#lib/components/BilanDetail.svelte";
  import type { BilanData } from "#lib/loaders.ts";

  export let data: BilanData;
</script>

<TopBar title={$t.nav.bilans} back="/bilans" backLabel={$t.nav.bilans} />
<div class="page detail-page">
  <BilanDetail {data} />
</div>
