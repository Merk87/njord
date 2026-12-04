#!/usr/bin/env bash
# The Python the desktop app carries: a standalone CPython 3.15 (python-build-standalone, MPL-2.0)
# with Njord and its dependencies from binary wheels, into <out>/python.
#   scripts/desktop/bundle_python.sh <target> <out>
#   target: aarch64-apple-darwin | x86_64-pc-windows-msvc
set -euo pipefail
TARGET="$1"; OUT="$2"
RELEASE="20261201"; PY="3.15.2"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BASE="https://github.com/astral-sh/python-build-standalone/releases/download/$RELEASE"
NAME="cpython-$PY+$RELEASE-$TARGET-install_only_stripped.tar.gz"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT

curl -fsSL -o "$WORK/$NAME" "$BASE/$NAME"
curl -fsSL -o "$WORK/SHA256SUMS" "$BASE/SHA256SUMS"
want="$(grep " $NAME\$" "$WORK/SHA256SUMS" | awk '{print $1}')"
if command -v sha256sum >/dev/null; then got="$(sha256sum "$WORK/$NAME" | awk '{print $1}')"
else got="$(shasum -a 256 "$WORK/$NAME" | awk '{print $1}')"; fi
[ -n "$want" ] && [ "$want" = "$got" ] || { echo "bundle_python: checksum mismatch for $NAME" >&2; exit 1; }

rm -rf "$OUT/python"; mkdir -p "$OUT"
tar -xzf "$WORK/$NAME" -C "$OUT"
case "$TARGET" in
  *windows*) PYBIN="$OUT/python/python.exe" ;;
  *) PYBIN="$OUT/python/bin/python3" ;;
esac
"$PYBIN" -m pip --disable-pip-version-check wheel --quiet --no-deps "$ROOT/apps/core" -w "$WORK/wheels"
"$PYBIN" -m pip --disable-pip-version-check install --quiet --only-binary=:all: "$WORK"/wheels/*.whl
# Compiled ahead: the app bundle is read-only at run time (PYTHONDONTWRITEBYTECODE).
"$PYBIN" -m compileall -q -j 0 "$OUT/python" >/dev/null || true
"$PYBIN" -c "import njord.desktop, cryptography, argon2, pydantic_core, segno; print('bundle_python: ok')"
