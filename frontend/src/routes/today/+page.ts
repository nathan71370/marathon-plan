
import { todayStore } from "#lib/stores/today.ts";
export const load = () => {
  todayStore.load();
  return {};
};
