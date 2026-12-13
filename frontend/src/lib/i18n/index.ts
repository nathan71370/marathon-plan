// French and English. The language follows the device until the header button
// is used; Inkrr's store remembers the choice (localStorage "marathon-lang").
import { derived, readable } from "svelte/store";
import { createLang, type Lang } from "@azrodorza/inkrr";
import { ApiError } from "#lib/api.ts";
import { fr, type Dict } from "./fr";
import { en } from "./en";
import { makeFormatters } from "#lib/utils/format.ts";
import { verdictMessage } from "./verdict";

export type { Lang, Dict };

export const langStore = createLang("marathon");

/** The current language, as a Svelte store. */
export const lang = readable<Lang>(langStore.get(), (set) =>
  langStore.subscribe(() => set(langStore.get())),
);

const DICTS: Record<Lang, Dict> = { fr, en };

/** The dictionary of the current language: `$t.plan.title`. */
export const t = derived(lang, ($lang) => DICTS[$lang]);

/** Dates, numbers, paces in the current locale: `$fmt.date(iso)`. */
export const fmt = derived(lang, ($lang) => makeFormatters($lang));

/** Label of a workout kind; unknown kinds are shown as stored. */
export const kindLabel = derived(t, ($t) => (kind: string) => $t.kind[kind] ?? kind);

/** Verdict label and messages come from the backend in French. */
export const verdictText = derived([t, lang], ([$t, $lang]) => ({
  label: (label: string) => $t.verdict[label] ?? label,
  message: (message: string) => verdictMessage(message, $lang),
}));

export function errorSentence(dict: Dict, e: unknown): string {
  if (e instanceof ApiError) {
    if (e.code && dict.errors[e.code]) return dict.errors[e.code];
    // Unknown code: what the server said is better than nothing.
    if (e.code === null && e.message && e.status !== 500) return e.message;
  }
  return dict.errors.generic;
}

/** A clear sentence for a failed API call: `$errText(e)`. */
export const errText = derived(t, ($t) => (e: unknown) => errorSentence($t, e));

/** Sentence for an error code stored on a failed proposal. */
export const codeText = derived(t, ($t) => (code: string | null) =>
  (code && $t.errors[code]) || $t.errors.generic,
);
