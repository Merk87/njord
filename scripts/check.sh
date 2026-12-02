#!/usr/bin/env bash
# Everything that must be green before work is considered done.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
step() { printf '\n== %s\n' "$1"; }

cd "$ROOT/apps/core"
step "backend: ruff";            .venv/bin/ruff check .
step "backend: format";          .venv/bin/ruff format --check .
step "scripts: ruff";            .venv/bin/ruff check --config pyproject.toml ../../scripts
step "scripts: format";          .venv/bin/ruff format --config pyproject.toml --check ../../scripts
step "backend: pytest";          .venv/bin/pytest
step "backend: dependency audit"; .venv/bin/pip-audit --skip-editable

cd "$ROOT/apps/dashboard"
step "frontend: typecheck";      pnpm tsc --noEmit
step "frontend: vitest";         pnpm vitest run
step "frontend: dependency audit"; pnpm audit --prod

cd "$ROOT"
step "secret scan";              apps/core/.venv/bin/python scripts/scan_secrets.py
printf '\nAll checks passed.\n'
