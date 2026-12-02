#!/usr/bin/env python3
"""Serve the demo household's API on this machine, for recording the public demo.

Used by scripts/build_demo.sh; run it with the backend's virtualenv:

    NJORD_DEMO_PASSWORD=... apps/core/.venv/bin/python scripts/demo_backend.py \
        --db /tmp/njord-demo/demo.db --today 2026-12-02 --port 8097

It creates the database (a new file outside the repository), signs in nobody, listens on
127.0.0.1 only and never fetches prices or rates.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "core"))

import uvicorn
from njord.demo import DemoRefused, demo_app, prepare_demo_db


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--today", required=True, type=date.fromisoformat)
    parser.add_argument("--port", required=True, type=int)
    args = parser.parse_args()
    password = os.environ.get("NJORD_DEMO_PASSWORD", "")
    if len(password) < 12:
        print(
            "NJORD_DEMO_PASSWORD must hold the demo sign-in's password", file=sys.stderr
        )
        return 1
    try:
        prepare_demo_db(args.db, args.today, password)
        app = demo_app(args.db, args.today)
    except DemoRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
