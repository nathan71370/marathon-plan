// Inkrr's two header buttons, bound to plain <button> elements through Svelte
// actions (Inkrr's own components are React).
import { bindLangToggle, bindThemeToggle, createTheme, type Lang } from "@azrodorza/inkrr";
import { langStore } from "#lib/i18n/index.ts";

export const theme = createTheme("marathon");

/** `<button class="lang-toggle" use:langToggle>` */
export function langToggle(node: HTMLElement) {
  const stop = bindLangToggle(langStore, node);
  return { destroy: stop };
}

/** `<button class="theme-toggle" use:themeToggle={$lang}>`: the label follows the language. */
export function themeToggle(node: HTMLElement, lang: Lang) {
  let stop = bindThemeToggle(theme, node, { lang });
  return {
    update(next: Lang) {
      stop();
      stop = bindThemeToggle(theme, node, { lang: next });
    },
    destroy() {
      stop();
    },
  };
}
