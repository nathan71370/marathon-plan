import type { Handle } from "@sveltejs/kit/hooks";
import { bootScript } from "@azrodorza/inkrr";

const BOOT = bootScript("marathon");

// SvelteKit does not run Vite's transformIndexHtml, so Inkrr's plugin cannot
// inject its boot script. This hook runs in dev and when the static SPA
// fallback (build/index.html) is generated, which is the only HTML we ship.
export const handle: Handle = ({ event, resolve }) =>
  resolve(event, {
    transformPageChunk: ({ html }) => html.replace("%inkrr.boot%", BOOT),
  });
