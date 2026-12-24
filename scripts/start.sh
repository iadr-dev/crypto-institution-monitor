#!/usr/bin/env bash
# Start the whale monitor: one process serves the API, Telegram bot, web dashboard (/) and mobile app (/m/).
#
# Usage: scripts/start.sh [--demo] [--dev] [--port N]
#   --demo     simulated data, no Hyperliquid API calls (overrides DEMO_MODE in .env)
#   --dev      auto-reload when backend code changes
#   --port N   listen on port N (default 8000, or $PORT)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${PORT:-8000}"
RELOAD=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --demo) export DEMO_MODE=true ;;
    --dev) RELOAD=(--reload --reload-dir "$ROOT/backend/app") ;;
    --port) PORT="${2:?--port needs a value}"; shift ;;
    -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (try --help)" >&2; exit 2 ;;
  esac
  shift
done

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is not installed. See https://docs.astral.sh/uv/getting-started/installation/" >&2
  exit 1
fi

if [[ ! -f "$ROOT/.env" ]]; then
  echo "Note: no .env found. Copy .env.example to .env to configure Telegram. Starting with defaults."
fi

cd "$ROOT/backend"
uv sync --locked --no-build --quiet

echo "Dashboard:  http://localhost:$PORT/"
echo "Mobile app: http://localhost:$PORT/m/"
echo "Health:     http://localhost:$PORT/api/health"
echo "Press Ctrl+C to stop."
exec uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers 1 "${RELOAD[@]}"
