#!/usr/bin/env bash
# Dev runner for the backend: bootstrap env, verify, launch uvicorn.
# Usage:
#   ./dev.sh              # check + launch
#   ./dev.sh --check      # check only (no server)
#   ./dev.sh --no-check   # skip tests/ruff, launch directly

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

# ── 1. Bootstrap .env + data dir ────────────────────────────────────────────
if [ ! -f .env ]; then
  echo "→ creating backend/.env with dev defaults (auth disabled, local paths)"
  FERNET_KEY=$(openssl rand -base64 32 | tr '+/' '-_' | tr -d '\n')
  ICS_TOKEN=$(openssl rand -hex 32)
  cat > .env <<EOF
# Dev-only — auth disabled, local data dir. Do NOT commit.
MARATHON_AUTH_TOKEN=
MARATHON_ENCRYPTION_KEY=${FERNET_KEY}
MARATHON_ICS_TOKEN=${ICS_TOKEN}
MARATHON_DATA_DIR=./data
MARATHON_DB_PATH=./data/marathon.db
MARATHON_TOKEN_DIR=./data/garmin_tokens
TZ=Europe/Paris
LOG_LEVEL=DEBUG
EOF
fi
mkdir -p data

# ── 2. Deps ─────────────────────────────────────────────────────────────────
echo "→ uv sync"
uv sync --quiet

# ── 3. Checks ───────────────────────────────────────────────────────────────
if [ "$CHECK" = "1" ]; then
  echo "→ pytest"
  uv run pytest -q

  echo "→ ruff check"
  if ! uv run ruff check app tests; then
    echo "⚠  ruff has findings (not blocking dev launch)"
  fi
fi

# ── 4. Seed DB on first run if Excel is around ──────────────────────────────
DEFAULT_XLSX="$HOME/Downloads/plan_marathon_lyon_final.xlsx"
if [ ! -s data/marathon.db ]; then
  if [ -f "$DEFAULT_XLSX" ]; then
    echo "→ seeding data/marathon.db from $DEFAULT_XLSX"
    uv run python scripts/seed_from_xlsx.py "$DEFAULT_XLSX"
  else
    echo "ℹ  no plan seeded (pass an xlsx to scripts/seed_from_xlsx.py)"
  fi
fi

# ── 5. Launch ───────────────────────────────────────────────────────────────
if [ "$LAUNCH" = "1" ]; then
  echo "→ uvicorn on http://localhost:8000  (Ctrl-C to stop)"
  exec uv run uvicorn app.main:app --reload --port 8000
fi
