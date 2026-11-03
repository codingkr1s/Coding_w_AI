#!/usr/bin/env bash
# Starts Wingman: PlantUML server (Docker), backend API and web UI.
#
#   ./start.sh          build the UI once and serve everything on http://localhost:8000
#   ./start.sh --dev    hot reload: API on :8000, UI dev server on http://localhost:5173
#   ./start.sh --mock   agents answer with canned demo data (no API key needed)
#
# Flags can be combined: ./start.sh --dev --mock
set -euo pipefail
cd "$(dirname "$0")"

DEV=0
for arg in "$@"; do
  case "$arg" in
    --dev) DEV=1 ;;
    --mock) export WINGMAN_LLM=mock ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  docker compose -f infra/docker-compose.yml up -d >/dev/null
  echo "✓ PlantUML server on http://localhost:18080"
else
  echo "! Docker is not running: diagrams fall back to the public plantuml.com server"
fi

if [ ! -x backend/.venv/bin/python ]; then
  echo "… creating the Python environment (first run only)"
  python3 -m venv backend/.venv
  backend/.venv/bin/pip install -q --upgrade pip
  backend/.venv/bin/pip install -q -e "./backend[dev]"
fi

if [ ! -d frontend/node_modules ]; then
  echo "… installing UI dependencies (first run only)"
  (cd frontend && npm install --no-audit --no-fund)
fi

[ "${WINGMAN_LLM:-}" = "mock" ] && echo "✓ Mock mode: no LLM calls are made"

if [ "$DEV" = 1 ]; then
  (cd backend && exec .venv/bin/uvicorn wingman.main:app --reload --port 8000) &
  API_PID=$!
  trap 'kill $API_PID 2>/dev/null' EXIT
  echo "→ Wingman (dev) on http://localhost:5173"
  cd frontend && npm run dev
else
  (cd frontend && npm run build >/dev/null)
  echo "✓ UI built"
  echo "→ Wingman on http://localhost:8000"
  cd backend && exec .venv/bin/uvicorn wingman.main:app --port 8000
fi
