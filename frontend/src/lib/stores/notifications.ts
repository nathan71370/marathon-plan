import { writable, type Writable } from "svelte/store";
import { api } from "#lib/api.ts";
import type { NotificationsState, MorningRecapConfig } from "#lib/types.ts";
import { pushSupported, isStandalone, currentSubscription, subscribe, unsubscribe } from "#lib/utils/push.ts";

function makeInitial(): NotificationsState {
  return {
    supported: pushSupported(),
    standalone: isStandalone(),
    permission: typeof Notification !== "undefined" ? Notification.permission : "default",
    subscribed: false,
    config: null,
  };
}

const internal: Writable<NotificationsState> = writable(makeInitial());

export const notifications = {
  subscribe: internal.subscribe,

  async refresh(): Promise<void> {
    const supported = pushSupported();
    const standalone = isStandalone();
    const permission = (typeof Notification !== "undefined" ? Notification.permission : "default") as NotificationsState["permission"];
    let subscribed = false;
    if (supported) {
      const s = await currentSubscription();
      subscribed = s !== null;
    }
    let config: MorningRecapConfig | null = null;
    try {
      config = await api.getMorningRecap();
    } catch {
      config = null;
    }
    internal.set({ supported, standalone, permission, subscribed, config });
  },

  async enable(): Promise<void> {
    await subscribe();
    await this.refresh();
  },

  async disable(): Promise<void> {
    await unsubscribe();
    await this.refresh();
  },

  async saveConfig(cfg: MorningRecapConfig): Promise<void> {
    await api.putMorningRecap(cfg);
    await this.refresh();
  },

  async sendTest(): Promise<{ sent: number; removed: number; subscription_count: number }> {
    return api.testPush();
  },
};
