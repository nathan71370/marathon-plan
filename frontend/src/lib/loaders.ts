// Data loading shared by the detail routes and the detail sheets.
import { api, ApiError } from "#lib/api.ts";
import type { Activity, Physiology, Workout } from "#lib/types.ts";

export type BilanData = {
  activity: Activity;
  workout: Workout | null;
  /** The run points at a session that no longer exists. */
  workoutMissing: boolean;
  phys: Physiology | null;
};

export async function loadBilan(id: string): Promise<BilanData> {
  const activity = await api.getActivity(id);

  let workout: Workout | null = null;
  let workoutMissing = false;
  if (activity.workout_id !== null) {
    try {
      workout = await api.getWorkout(activity.workout_id);
    } catch (e) {
      const msg = (e as Error).message ?? "";
      const gone =
        (e instanceof ApiError && e.status === 404) ||
        msg.toLowerCase().includes("not found");
      if (!gone) throw e;
      workoutMissing = true;
    }
  }

  let phys: Physiology | null = null;
  try {
    phys = await api.getPhysiology();
  } catch {
    // 404 is normal without a plan: the zone bar copes with it.
  }

  return { activity, workout, workoutMissing, phys };
}
