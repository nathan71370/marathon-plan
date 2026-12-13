import { writable } from "svelte/store";

const internal = writable<string | null>(null);
let timer: ReturnType<typeof setTimeout> | null = null;

/** A short message at the bottom of the screen (Inkrr's `.toast`). */
export const toast = {
  subscribe: internal.subscribe,
  show(message: string, ms = 3500) {
    if (timer) clearTimeout(timer);
    internal.set(message);
    timer = setTimeout(() => internal.set(null), ms);
  },
};
