
import { planStore } from "#lib/stores/plan.ts";
export const load = ({ params }: { params: { n: string } }) => {
  planStore.load();
  return { weekNumber: Number(params.n) };
};
