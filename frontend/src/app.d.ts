// See https://kit.svelte.dev/docs/types#app
import type { Activity, Physiology, Workout } from "#lib/types.ts";

declare global {
  namespace App {
    // interface Error {}
    // interface Locals {}
    // interface PageData {}
    // interface Platform {}
    interface PageState {
      /** A detail opened as a side sheet over the current page (shallow routing). */
      detail?:
        | { kind: "workout"; data: { workout: Workout } }
        | {
            kind: "bilan";
            data: {
              activity: Activity;
              workout: Workout | null;
              workoutMissing: boolean;
              phys: Physiology | null;
            };
          };
    }
  }
}

export {};
