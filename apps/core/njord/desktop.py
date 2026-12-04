"""The desktop app's entry point: Njord on this computer, for the app's own window.

    python -m njord.desktop --port <port> --data-dir <folder> [--static-dir <dashboard>]

Serves on 127.0.0.1 only; sharing on the home network is a separate listener it manages
(njord/sharing). The app sets NJORD_HOST_TOKEN and hands the same token to its window, so the window
alone can fetch the setup code and use the host-only routes. Prints `NJORD READY <port>` once it
answers, and exits as soon as its stdin closes: when the app quits or crashes, nothing keeps
listening.
"""

import argparse
import asyncio
import sys
import threading
from pathlib import Path

import uvicorn

from njord.api.app import create_app
from njord.cli import upgrade_schema
from njord.config import Settings
from njord.db import session_scope
from njord.sharing.listeners import Listeners


def _watch_stdin(loop: asyncio.AbstractEventLoop, server: uvicorn.Server) -> None:
    """Block on stdin in a thread; end of file means the app has gone away."""
    for _ in sys.stdin:
        pass
    loop.call_soon_threadsafe(setattr, server, "should_exit", True)


async def _serve(app, port: int, listeners: Listeners) -> None:
    config = uvicorn.Config(
        app, host="127.0.0.1", port=port, log_level="warning", server_header=False
    )
    server = uvicorn.Server(config)
    loop = asyncio.get_running_loop()
    threading.Thread(target=_watch_stdin, args=(loop, server), daemon=True).start()
    serving = asyncio.create_task(server.serve())
    while not server.started:
        if serving.done():
            serving.result()
            return
        await asyncio.sleep(0.02)
    print(f"NJORD READY {port}", flush=True)
    watch = asyncio.create_task(listeners.run_watch(lambda: session_scope(app.state.engine)))
    try:
        await serving
    finally:
        watch.cancel()
        await listeners.stop_all()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--static-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    args.data_dir.mkdir(parents=True, exist_ok=True)
    db = args.data_dir / "njord.db"
    upgrade_schema(db)
    settings = Settings(
        _env_file=None,  # never a .env from wherever the app happens to start
        db_path=db,
        static_dir=args.static_dir,
        allowed_hosts=["localhost", "127.0.0.1"],
        fx_auto_fetch=False,  # off by default in the app (the switch comes with Settings)
        announce_setup_code=False,
    )
    app = create_app(settings=settings)
    listeners = Listeners(app, args.data_dir / "sharing")
    app.state.listeners = listeners
    asyncio.run(_serve(app, args.port, listeners))
    return 0


if __name__ == "__main__":
    sys.exit(main())
