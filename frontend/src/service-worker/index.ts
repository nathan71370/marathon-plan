import { version } from "$app/env";
import { assets, immutable } from "$app/manifest";
import { self } from "$app/service-worker";

// Bump the prefix when the caching rules change (v2: static SPA build, Inkrr look).
const CACHE = `marathon-v2-${version}`;
// The app shell: everything Vite built, plus the files of static/. Both lists are
// relative to the folder the app is served from, which is where this script lives.
const ASSETS = [...immutable, ...assets].map((f) => new URL(f.path, self.location.href).pathname);
/** The single HTML page of the app (SPA fallback), used when offline. */
const SHELL = "/index.html";

const isHtml = (r: Response) => r.ok && (r.headers.get("content-type") ?? "").includes("text/html");

/**
 * Stores the app's HTML page under SHELL. Best effort: without it the app
 * still works online. Every page URL answers with the same page (SPA), so "/"
 * is a fine second source when the server does not expose /index.html.
 */
async function cacheShell(cache: Cache): Promise<void> {
  for (const url of [SHELL, "/"]) {
    try {
      const r = await fetch(url, { cache: "reload" });
      if (isHtml(r)) {
        await cache.put(SHELL, r);
        return;
      }
    } catch {
      // try the next one
    }
  }
}

self.addEventListener("install", (e) => {
  e.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    await cache.addAll(ASSETS);
    await cacheShell(cache);
    self.skipWaiting();
  })());
});

self.addEventListener("activate", (e) => {
  e.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)));
    await self.clients.claim();
  })());
});

self.addEventListener("push", (e: PushEvent) => {
  if (!e.data) return;
  let data: Record<string, unknown> = {};
  try {
    data = e.data.json();
  } catch {
    data = { title: "Marathon", body: e.data.text() };
  }
  const title = (data.title as string) ?? "Marathon";
  const options: NotificationOptions = {
    body: (data.body as string) ?? "",
    icon: (data.icon as string) ?? "/icons/icon-192.png",
    badge: "/icons/icon-192.png",
    tag: (data.tag as string) ?? "marathon",
    data: data.data ?? {},
  };
  e.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", (e: NotificationEvent) => {
  e.notification.close();
  const payload = (e.notification.data ?? {}) as { workout_id?: number };
  const target = payload.workout_id ? `/workout/${payload.workout_id}` : "/today";
  e.waitUntil((async () => {
    const all = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const client of all) {
      if (client.url.includes(target)) {
        return client.focus();
      }
    }
    return self.clients.openWindow(target);
  })());
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.origin !== self.location.origin) return;

  // API: never cached. Always the network; offline is a clean failure that the
  // stores turn into "last known version" (IndexedDB).
  if (url.pathname.startsWith("/api/") || url.pathname === "/api") {
    e.respondWith(fetch(e.request).catch(() => new Response(
      JSON.stringify({ error: { code: "offline" } }),
      { status: 503, headers: { "content-type": "application/json" } },
    )));
    return;
  }

  if (e.request.method !== "GET") return;

  // Pages: the network first (always the latest build), the cached shell offline.
  if (e.request.mode === "navigate") {
    e.respondWith((async () => {
      try {
        const r = await fetch(e.request);
        // Keep the offline copy of the page fresh.
        if (isHtml(r)) {
          const copy = r.clone();
          e.waitUntil(caches.open(CACHE).then((cache) => cache.put(SHELL, copy)));
        }
        return r;
      } catch {
        const shell = await caches.match(SHELL);
        return shell ?? new Response("offline", { status: 503 });
      }
    })());
    return;
  }

  // Assets: cache-first.
  e.respondWith((async () => {
    const cached = await caches.match(e.request);
    if (cached) return cached;
    try {
      const r = await fetch(e.request);
      if (r.ok) {
        const cache = await caches.open(CACHE);
        cache.put(e.request, r.clone());
      }
      return r;
    } catch {
      return new Response("offline", { status: 503 });
    }
  })());
});
