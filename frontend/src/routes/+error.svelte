<script lang="ts">
  import { page } from "$app/state";
  import { t } from "#lib/i18n/index.ts";
  import TopBar from "#lib/components/TopBar.svelte";
</script>

<TopBar title={String(page.status)} />
<div class="empty">
  <p class="subhead">{page.status === 404 ? $t.bilans.notFound : $t.errors.generic}</p>
  <a class="btn" href="/today">{$t.nav.today}</a>
</div>
