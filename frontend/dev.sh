#!/usr/bin/env bash
# Dev runner for the frontend: install deps, typecheck, launch vite.
# Usage:
#   ./dev.sh              # check + launch
#   ./dev.sh --check      # check only (no server)
#   ./dev.sh --no-check   # skip svelte-check, launch directly

set -euo pipefail
cd "$(dirname "$0")"

CHECK=1
LAUNCH=1
for arg in "$@"; do
  case "$arg" in
    --check)    LAUNCH=0 ;;
    --no-check) CHECK=0 ;;
    -h|--help)
      sed -n '2,6p' "$0"; exit 0 ;;
    *) echo "unknown flag: $arg" >&2; exit 1 ;;
  esac
done

# ── 1. Deps ─────────────────────────────────────────────────────────────────
if [ ! -d node_modules ] || [ package.json -nt node_modules ]; then
  echo "→ npm install"
  npm install --silent
fi

# ── 2. Check ────────────────────────────────────────────────────────────────
if [ "$CHECK" = "1" ]; then
  echo "→ svelte-check"
  npm run check
fi

# ── 3. Launch ───────────────────────────────────────────────────────────────
if [ "$LAUNCH" = "1" ]; then
  echo "→ vite dev on http://localhost:5173  (proxy /api → :8000, Ctrl-C to stop)"
  exec npm run dev
fi
