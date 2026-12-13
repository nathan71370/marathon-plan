import adapter from "@sveltejs/adapter-static";
import { sveltekit } from "@sveltejs/kit/vite";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  // The API that the dev and preview servers proxy to (the FastAPI backend).
  // Override with MARATHON_API_URL when it does not listen on :8000.
  const api = loadEnv(mode, ".", "MARATHON_").MARATHON_API_URL ?? "http://localhost:8000";
  const proxy = { "/api": { target: api, changeOrigin: true } };

  return {
    plugins: [
      tailwindcss(),
      // SvelteKit's own configuration lives here since SvelteKit 3 (no svelte.config.js).
      // It also builds and registers the service worker (src/service-worker/index.ts).
      sveltekit({
        // Single-page app: the FastAPI backend serves build/ and falls back to index.html.
        adapter: adapter({ pages: "build", assets: "build", fallback: "index.html" }),
        // One HTML page answers every URL (and is reused offline by the service
        // worker): its asset links must not depend on the URL it was served at.
        paths: { relative: false },
      }),
    ],
    server: { proxy },
    preview: { proxy },
  };
});
