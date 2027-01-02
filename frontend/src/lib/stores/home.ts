import { writable } from "svelte/store";
import { api } from "#lib/api.ts";

/** Where the home button of the header leads (the server's HOME_URL); null: no button. */
export const homeHref = writable<string | null>(null);

let asked = false;

/** Asks the server once, from the signed-in screens. Without an answer there is just no button. */
export function loadHome() {
  if (asked) return;
  asked = true;
  api.config().then((c) => homeHref.set(c.home_url), () => { asked = false; });
}
