"""The desktop app's entry point: serves on loopback, says when it is ready, hands the setup code
only to the app's window, and stops when the app goes away (its stdin closes)."""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

TOKEN = "d" * 64


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(tmp_path, port):
    env = {**os.environ, "NJORD_HOST_TOKEN": TOKEN}
    env.pop("NJORD_DB_PATH", None)
    return subprocess.Popen(
        [sys.executable, "-m", "njord.desktop", "--port", str(port), "--data-dir", str(tmp_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
        text=True,
    )


def wait_ready(proc, port, seconds=30) -> list[str]:
    lines, deadline = [], time.monotonic() + seconds
    while time.monotonic() < deadline:
        line = proc.stdout.readline()
        if not line:
            break
        lines.append(line)
        if line.strip() == f"NJORD READY {port}":
            return lines
    raise AssertionError(f"never ready: {lines}")


def get(port, path, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=headers or {})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, r.read()


def test_the_entry_point_serves_on_loopback_and_hands_the_setup_code_only_to_its_window(tmp_path):
    port = free_port()
    with start(tmp_path, port) as proc:
        try:
            lines = wait_ready(proc, port)
            assert not any("Setup code" in line for line in lines)  # never in its output
            assert get(port, "/api/meta/health")[0] == 200
            status, body = get(port, "/api/host/setup-code", {"X-Njord-Host": TOKEN})
            assert status == 200 and json.loads(body)["code"]
            assert (tmp_path / "njord.db").exists()
        finally:
            proc.stdin.close()
            proc.wait(timeout=10)


def test_it_exits_when_its_parent_goes_away(tmp_path):
    port = free_port()
    with start(tmp_path, port) as proc:
        wait_ready(proc, port)
        proc.stdin.close()  # what happens when the app quits or crashes
        assert proc.wait(timeout=3) == 0
    with socket.socket() as s:
        assert s.connect_ex(("127.0.0.1", port)) != 0
