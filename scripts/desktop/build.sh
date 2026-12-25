#!/usr/bin/env bash
# Build the desktop app on this machine (macOS: Njord.app; Windows, in Git Bash: the installer).
# Unsigned until signing is decided: nothing here publishes anything.
#   scripts/desktop/build.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
case "$(uname -s)" in
  Darwin) TARGET="aarch64-apple-darwin"; BUNDLES="app" ;;
  MINGW*|MSYS*|CYGWIN*) TARGET="x86_64-pc-windows-msvc"; BUNDLES="nsis" ;;
  *) echo "build.sh: build the desktop app on macOS or Windows" >&2; exit 1 ;;
esac
RES="$ROOT/apps/desktop/resources"
# pnpm runs inside each app's folder, so corepack uses the version that app pins.
(cd "$ROOT/apps/dashboard" && pnpm install --frozen-lockfile && pnpm build)
rm -rf "$RES/dashboard"; mkdir -p "$RES"; cp -R "$ROOT/apps/dashboard/dist" "$RES/dashboard"
"$ROOT/scripts/desktop/bundle_python.sh" "$TARGET" "$RES"
cd "$ROOT/apps/desktop"
pnpm install --frozen-lockfile
pnpm tauri build --bundles "$BUNDLES"
# An incomplete signature makes macOS call a downloaded app damaged, with no way to open it.
if [ "$BUNDLES" = app ]; then
  codesign --verify --deep --strict "$ROOT/apps/desktop/src-tauri/target/release/bundle/macos/Njord.app"
fi
echo "build.sh: done; see apps/desktop/src-tauri/target/release/bundle/"
