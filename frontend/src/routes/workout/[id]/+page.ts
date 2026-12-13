import { error } from "@sveltejs/kit";
import { api, ApiError } from "#lib/api.ts";

export const load = async ({ params }: { params: { id: string } }) => {
  try {
    return { workout: await api.getWorkout(Number(params.id)) };
  } catch (e) {
    throw error(e instanceof ApiError && e.status !== 401 ? e.status : 500, (e as Error).message);
  }
};
