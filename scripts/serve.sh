#!/usr/bin/env bash
# Build the dashboard and serve it together with the API from ONE process on http://127.0.0.1:8090.
# Same origin, so the SameSite=Strict session cookie works with no proxy. Localhost only.
#   scripts/serve.sh            # port 8090
#   PORT=8091 scripts/serve.sh
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ -f "$ROOT/.env" ]; then set -a; . "$ROOT/.env"; set +a; fi
export NJORD_DB_PATH="${NJORD_DB_PATH:-$ROOT/data/njord.db}"
case "$NJORD_DB_PATH" in /*) ;; *) NJORD_DB_PATH="$ROOT/$NJORD_DB_PATH" ;; esac
export NJORD_DB_PATH
PORT="${PORT:-8090}"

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
pnpm build >/dev/null

# Exchange rates come from a public service (currency pair and dates only leave this machine).
export NJORD_FX_AUTO_FETCH="${NJORD_FX_AUTO_FETCH:-1}"
export NJORD_STATIC_DIR="$ROOT/apps/dashboard/dist"
cd "$ROOT/apps/core"
echo "Njord: http://localhost:$PORT   (database: $NJORD_DB_PATH)"
exec .venv/bin/uvicorn njord.api.app:create_app --factory --host 127.0.0.1 --port "$PORT"
