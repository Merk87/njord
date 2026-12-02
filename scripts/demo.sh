#!/usr/bin/env bash
# Build the public demo and the landing page as GitHub Pages will serve them, and serve them here:
# http://127.0.0.1:8096/njord/ (landing) and http://127.0.0.1:8096/njord/demo/ (demo).
# Uses a temporary database, never data/. Output in build/ (git-ignored). Ctrl+C to stop.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SITE="$ROOT/build/demo-site"
PORT="${DEMO_PREVIEW_PORT:-8096}"

rm -rf "$SITE"
mkdir -p "$SITE/njord"
cp -R "$ROOT/site/." "$SITE/njord/"
"$ROOT/scripts/build_demo.sh" "$SITE/njord/demo"
echo "serving http://127.0.0.1:$PORT/njord/demo/"
exec python3 -m http.server --bind 127.0.0.1 --directory "$SITE" "$PORT"
