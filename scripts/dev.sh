#!/usr/bin/env bash
# Run the backend (127.0.0.1:8000) and the dashboard (127.0.0.1:5173) for local development.
# First run: scripts/dev.sh, then in another terminal:
#   apps/core/.venv/bin/python -m njord.cli seed-demo        (optional synthetic data)
#   apps/core/.venv/bin/python -m njord.cli create-user --username you --member "Your name"
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ -f "$ROOT/.env" ]; then set -a; . "$ROOT/.env"; set +a; fi
export NJORD_DB_PATH="${NJORD_DB_PATH:-$ROOT/data/njord.db}"
case "$NJORD_DB_PATH" in /*) ;; *) NJORD_DB_PATH="$ROOT/$NJORD_DB_PATH" ;; esac
export NJORD_DB_PATH

cd "$ROOT/apps/core"
PY="${PYTHON:-python3.15}"
# A virtualenv made with an older Python is rebuilt: Njord needs 3.15 (it only holds installed packages).
if [ -d .venv ] && ! .venv/bin/python -c 'import sys; sys.exit(sys.version_info < (3, 15))' 2>/dev/null; then
  echo "rebuilding apps/core/.venv for Python 3.15"
  rm -rf .venv
fi
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/pip install -q -e '.[dev]'
.venv/bin/python -m njord.cli init-db

cd "$ROOT/apps/dashboard"
pnpm install --frozen-lockfile >/dev/null

cd "$ROOT/apps/core"
.venv/bin/uvicorn njord.api.app:create_app --factory --host 127.0.0.1 --port 8000 &
API_PID=$!
trap 'kill $API_PID 2>/dev/null || true' EXIT INT TERM

cd "$ROOT/apps/dashboard"
echo "Dashboard: http://127.0.0.1:5173   API: http://127.0.0.1:8000"
pnpm dev
