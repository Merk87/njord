#!/usr/bin/env bash
# Build the public demo into OUT, the folder served at /njord/demo/ on GitHub Pages.
#
#   scripts/build_demo.sh build/demo
#
# 1. Serves the synthetic demo household's API on this machine, from a new temporary database
#    (scripts/demo_backend.py; never data/, never the network).
# 2. Renders every page a visitor can reach and records the answers (apps/dashboard/demo/).
# 3. Builds the dashboard in demo mode, which reads those answers instead of an API.
# Fails if anything fails, if the day changes while recording, above 25 MB, or if the secret
# scanner finds anything in the result.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[ $# -eq 1 ] || { echo "usage: scripts/build_demo.sh OUT" >&2; exit 2; }
mkdir -p "$(dirname "$1")"
OUT="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
PY="${NJORD_PYTHON:-$ROOT/apps/core/.venv/bin/python}"
MAX_BYTES=$((25 * 1000 * 1000))

WORK="$(mktemp -d)"
PID=""
cleanup() {
  [ -n "$PID" ] && kill "$PID" 2>/dev/null || true
  rm -rf "$WORK"
}
trap cleanup EXIT

# The backend reads the real date, so the demo's today is this machine's today.
TODAY="$(date +%F)"
PORT="$("$PY" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"
NJORD_DEMO_PASSWORD="$("$PY" -c 'import secrets; print(secrets.token_urlsafe(24))')"
export NJORD_DEMO_PASSWORD

echo "demo: recording the household for $TODAY"
"$PY" "$ROOT/scripts/demo_backend.py" --db "$WORK/demo.db" --today "$TODAY" --port "$PORT" >"$WORK/backend.log" 2>&1 &
PID=$!
for _ in $(seq 1 60); do
  curl -fs "http://127.0.0.1:$PORT/api/meta/health" >/dev/null 2>&1 && break
  sleep 1
done
curl -fs "http://127.0.0.1:$PORT/api/meta/health" >/dev/null || { cat "$WORK/backend.log" >&2; exit 1; }

cd "$ROOT/apps/dashboard"
DEMO_API="http://127.0.0.1:$PORT" DEMO_PASSWORD="$NJORD_DEMO_PASSWORD" DEMO_OUT="$WORK/answers" VITE_DEMO_TODAY="$TODAY" \
  pnpm exec vitest run --config vitest.demo.config.ts
kill "$PID"
wait "$PID" 2>/dev/null || true
PID=""
[ "$(date +%F)" = "$TODAY" ] || { echo "demo: the day changed while recording; run it again" >&2; exit 1; }

echo "demo: building the dashboard"
rm -rf "$OUT"
VITE_DEMO_TODAY="$TODAY" pnpm exec vite build --mode demo --outDir "$OUT" --emptyOutDir --logLevel warn
cp -R "$WORK/answers" "$OUT/demo-data"

BYTES="$("$PY" -c 'import os, sys; print(sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(sys.argv[1]) for f in fs))' "$OUT")"
[ "$BYTES" -le "$MAX_BYTES" ] || { echo "demo: $BYTES bytes, over the 25 MB limit" >&2; exit 1; }
find "$OUT" -type f -print0 | xargs -0 "$PY" "$ROOT/scripts/scan_secrets.py" --root "$ROOT" --files
echo "demo: ready in $OUT ($((BYTES / 1000)) kB, today $TODAY)"
