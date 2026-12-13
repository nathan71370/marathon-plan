import { error } from "@sveltejs/kit";
import { loadBilan } from "#lib/loaders.ts";

export async function load({ params }: { params: { id: string } }) {
  try {
    return await loadBilan(params.id);
  } catch {
    throw error(404, "Not found");
  }
}
